"""LangGraph workflow (one run per analysed document), following the product flow:

    Upload -> Document Classification -> Text Extraction -> Contract Extraction (bounded retry)
           -> [Financial Analysis || Risk Detection]   (parallel fan-out)
           -> Verification -> Evidence sufficient?
                 yes -> Generate Report -> finalize
                 no  -> Human Review (interrupt, checkpointed) -> Verification (loop)
    scanned PDF -> ocr_required;  unknown type -> unsupported;  any node error -> fail

Nodes open their own DB sessions (parallel branches run in threads) and keep only JSON-safe
data in the state, so the Postgres checkpointer can persist a run paused for review.
"""

import json
import logging
import operator
import time
from datetime import UTC, date, datetime
from typing import Annotated, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.agents import analysis as A
from app.agents.classify import classify
from app.agents.extraction import (
    Candidate,
    VerifiedField,
    extract_llm,
    extract_rules,
    serialize,
    verify_field,
)
from app.agents.fields import DOC_TYPE_LABELS, FIELDS_BY_TYPE, FieldSpec
from app.agents.report import build_report
from app.config import get_settings
from app.db import SessionLocal
from app.models import AnalysisRun, Chunk, Contract, Document, Finding, LLMCall
from app.security import scan_for_injection
from app.services.ingest import index_chunks
from app.services.llm import UsageLog

log = logging.getLogger(__name__)


def _last(a, b):
    return b if b is not None else a


class LeaseState(TypedDict, total=False):
    document_id: str
    pages: list[tuple[int, str]]
    doc_type: str
    classification: dict
    rule_candidates: dict
    llm_candidates: dict
    fields: dict
    attempts: int
    feedback: str | None
    contract_id: str | None
    fin_drafts: list[dict]
    risk_drafts: list[dict]
    fin_basis: str
    risk_basis: str
    evidence_sufficient: bool
    review_rounds: int
    outcome: str
    error: Annotated[str | None, _last]
    trace: Annotated[list[dict], operator.add]


def _usage(config: RunnableConfig) -> UsageLog:
    return config["configurable"]["usage"]


def _today(config: RunnableConfig) -> date:
    return config["configurable"].get("today") or date.today()


def _progress(doc_id: str, pct: int, msg: str, status: str = "processing") -> None:
    with SessionLocal() as db:
        doc = db.get(Document, doc_id)
        if doc:
            doc.progress, doc.progress_message, doc.status = max(doc.progress or 0, pct), msg, status
            db.commit()


def node(name: str, pct: int, msg: str):
    """Wrap a node: progress update, timing trace and error capture (errors go to `fail`)."""

    def deco(fn):
        def wrapper(state: LeaseState, config: RunnableConfig) -> dict:
            usage = _usage(config)
            _progress(state["document_id"], pct, msg)
            started, calls_before = time.perf_counter(), len(usage.calls)
            try:
                out = fn(state, config) or {}
                status = "ok"
            except GraphBubbleUp:  # interrupt() for human review: let LangGraph pause the run
                raise
            except Exception as exc:  # noqa: BLE001 - routed to the fail node
                log.exception("node %s failed", name)
                out = {"error": f"{msg.rstrip('.…')} failed: {type(exc).__name__}: {str(exc)[:300]}"}
                status = "error"
            out["trace"] = [
                {
                    "node": name,
                    "ms": int((time.perf_counter() - started) * 1000),
                    "status": status,
                    "llm_calls": len(usage.calls) - calls_before,
                }
            ]
            return out

        wrapper.__name__ = name
        return wrapper

    return deco


# --- 1. classification ----------------------------------------------------------------------


@node("document_classification", 15, "Classifying document…")
def classification_node(state: LeaseState, config: RunnableConfig) -> dict:
    with SessionLocal() as db:
        doc = db.get(Document, state["document_id"])
        pages = [(p.page_number, p.text) for p in doc.pages]
        result = classify(pages, _usage(config), get_settings().llm_enabled)
        doc.doc_type, doc.doc_type_confidence = result.doc_type, result.confidence
        db.commit()
    return {
        "pages": pages,
        "doc_type": result.doc_type,
        "classification": result.model_dump(),
        "attempts": 0,
        "review_rounds": 0,
    }


# --- 2. text extraction -----------------------------------------------------------------------


@node("text_extraction", 30, "Extracting text, checking for scans and indexing clauses…")
def text_extraction_node(state: LeaseState, config: RunnableConfig) -> dict:
    """Page-preserving text is already stored at upload; here we detect scanned pages, screen
    for prompt injection and build the pgvector index used by the assistant."""
    with SessionLocal() as db:
        doc = db.get(Document, state["document_id"])
        pages = state["pages"]
        doc.ocr_required = any(len(p.text.strip()) < 40 and p.image_count for p in doc.pages)
        doc.security_flags = [{"page": h.page, "line": h.line} for h in scan_for_injection(pages)]
        if any(len(t.strip()) >= 40 for _, t in pages):
            index_chunks(db, doc, pages)
        db.commit()
    return {}


def route_after_text(state: LeaseState) -> str:
    if state.get("error"):
        return "fail"
    if not any(len(t.strip()) >= 40 for _, t in state["pages"]):
        return "ocr_required"
    return "contract_extraction" if state["doc_type"] in FIELDS_BY_TYPE else "unsupported"


# --- 3. contract extraction -----------------------------------------------------------------


@node("contract_extraction", 50, "Extracting contract data and verifying every value…")
def contract_extraction_node(state: LeaseState, config: RunnableConfig) -> dict:
    s = get_settings()
    doc_type, pages = state["doc_type"], state["pages"]
    attempts = state.get("attempts", 0) + 1
    stored_rules = state.get("rule_candidates")
    rules = (
        {k: Candidate(**v) if v else None for k, v in stored_rules.items()}
        if stored_rules
        else extract_rules(doc_type, pages)
    )
    llm = None
    if s.llm_enabled:
        try:
            llm = extract_llm(doc_type, pages, _usage(config), state.get("feedback"))
        except Exception as exc:  # noqa: BLE001 - deterministic extraction still stands
            log.warning("LLM extraction failed, using rules only: %s", exc)
    with SessionLocal() as db:
        doc = db.get(Document, state["document_id"])
        fields = merge_fields(doc, doc_type, dict(pages), rules, llm)
        failed = [
            n
            for n in A.CRITICAL.get(doc_type, ())
            if fields[n]["validation_status"] in ("unsupported", "invalid", "conflict")
        ]
        feedback = (
            "; ".join(f"{n}: {fields[n]['reason'] or fields[n]['validation_status']}" for n in failed) or None
        )
        if feedback and s.llm_enabled and attempts < s.max_extraction_attempts:
            # bounded retry: try again with the verification feedback
            return {
                "attempts": attempts,
                "feedback": feedback,
                "rule_candidates": _cands(rules),
                "fields": fields,
            }
        doc.extraction = {
            "doc_type": doc_type,
            "fields": fields,
            "attempts": attempts,
            "classification": state["classification"],
            "method": "llm+rules" if s.llm_enabled else "rules",
        }
        contract_id = _link_contract(db, doc, doc_type, fields)
        db.commit()
    return {
        "attempts": attempts,
        "feedback": None,
        "fields": fields,
        "rule_candidates": _cands(rules),
        "contract_id": contract_id,
    }


def _cands(c: dict) -> dict:
    return {k: (vars(v).copy() if v else None) for k, v in c.items()}


def _link_contract(db: Session, doc: Document, doc_type: str, fields: dict) -> str | None:
    ref = fields.get("contract_reference", {}).get("value")
    contract = db.get(Contract, doc.contract_id) if doc.contract_id else None
    tenant_contracts = db.scalars(select(Contract).where(Contract.tenant_id == doc.tenant_id)).all()
    if contract is None and ref:
        contract = next((c for c in tenant_contracts if c.reference == ref), None)
    if contract is None:
        addr = _norm_addr(fields.get("property_address", {}).get("value"))
        if addr:
            contract = next((c for c in tenant_contracts if _norm_addr(c.property_address) == addr), None)
    if contract is None and doc_type == "lease_agreement":
        contract = Contract(tenant_id=doc.tenant_id, reference=ref, title="")
        db.add(contract)
        db.flush()
    if contract is None:
        return None
    if doc_type == "lease_agreement":
        for attr in ("tenant_name", "landlord_name", "property_address"):
            if fields.get(attr, {}).get("value"):
                setattr(contract, attr, fields[attr]["value"])
        contract.reference = contract.reference or ref
        contract.title = (
            " · ".join(x for x in (contract.tenant_name, contract.property_address or ref) if x) or "Lease"
        )
    doc.contract_id = contract.id
    db.execute(update(Chunk).where(Chunk.document_id == doc.id).values(contract_id=contract.id))
    return str(contract.id)


def route_after_extraction(state: LeaseState) -> str | list[str]:
    if state.get("error"):
        return "fail"
    if state.get("feedback"):
        return "contract_extraction"
    if not state.get("contract_id"):
        return "finalize"
    return ["financial_analysis", "risk_detection"]  # parallel fan-out


# --- 4a / 4b. financial analysis || risk detection ------------------------------------------


def _contract_docs(db: Session, contract_id: str, include_id: str | None):
    docs = load_docs(db, contract_id, include_id)
    leases = [d for d in docs if d.doc_type == "lease_agreement"]
    by = {t: [d for d in docs if d.doc_type == t] for t in ("amendment", "invoice", "rent_adjustment_letter")}
    lease = leases[-1] if leases else None
    return docs, lease, by, A.build_terms(lease, by["amendment"])


def _docs_fingerprint(docs: list[A.Doc]) -> str:
    """Which documents (and which extraction of each) an analysis was based on."""
    import hashlib

    raw = "|".join(
        f"{d.id}:{hashlib.sha1(json.dumps(d.fields, sort_keys=True, default=str).encode()).hexdigest()}"  # noqa: S324
        for d in sorted(docs, key=lambda d: d.id)
    )
    return hashlib.sha1(raw.encode()).hexdigest()  # noqa: S324


def _lock_contract(db: Session, contract_id: str) -> None:
    """Serialise contract-level writes (verification, report) across concurrent runs."""
    from sqlalchemy import text

    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"contract:{contract_id}"})


@node("financial_analysis", 65, "Comparing invoices with contract terms…")
def financial_node(state: LeaseState, config: RunnableConfig) -> dict:
    with SessionLocal() as db:
        docs, _, by, terms = _contract_docs(db, state["contract_id"], state["document_id"])
    _, drafts = A.financial_analysis(terms, by["invoice"], _today(config))
    return {"fin_drafts": [A.draft_to_dict(d) for d in drafts], "fin_basis": _docs_fingerprint(docs)}


@node("risk_detection", 65, "Detecting risky clauses and deadlines…")
def risk_node(state: LeaseState, config: RunnableConfig) -> dict:
    with SessionLocal() as db:
        docs, lease, by, terms = _contract_docs(db, state["contract_id"], state["document_id"])
    drafts = A.detect_risks(lease, by["amendment"], by["rent_adjustment_letter"], _today(config), terms)
    return {"risk_drafts": [A.draft_to_dict(d) for d in drafts], "risk_basis": _docs_fingerprint(docs)}


# --- 5. verification + evidence gate ------------------------------------------------------


@node("verification", 80, "Verifying evidence for every finding…")
def verification_node(state: LeaseState, config: RunnableConfig) -> dict:
    if state.get("error"):
        # a parallel branch failed: never rebuild findings from a partial draft set
        return {}
    today = _today(config)
    with SessionLocal() as db:
        _lock_contract(db, state["contract_id"])
        contract = db.get(Contract, state["contract_id"])
        docs, lease, by, terms = _contract_docs(db, state["contract_id"], state["document_id"])
        financial, fin = A.financial_analysis(terms, by["invoice"], today)
        basis = _docs_fingerprint(docs)
        if state.get("fin_basis") == basis == state.get("risk_basis"):
            drafts = [
                A.draft_from_dict(d) for d in state.get("fin_drafts", []) + state.get("risk_drafts", [])
            ]
        else:
            # documents changed since the parallel agents ran (another upload, a resumed review):
            # recompute from the current documents so no newer finding is dropped
            risks = A.detect_risks(lease, by["amendment"], by["rent_adjustment_letter"], today, terms)
            drafts = fin + risks
        checked = A.verify(docs, drafts, contract.reference)
        stored = sync_findings(db, contract, checked)
        sufficient = not any(f.status == "pending_review" for f in stored)
        # verified figures are published right away (dashboard); the report waits for the gate
        contract.terms, contract.financial = _jsonable(terms), _jsonable(financial)
        contract.review_status = "clear" if sufficient else "needs_review"
        db.commit()
    return {"evidence_sufficient": sufficient}


def route_after_verification(state: LeaseState) -> str:
    if state.get("error"):
        return "fail"
    return "report" if state.get("evidence_sufficient") else "human_review"


@node("human_review", 85, "Waiting for human review of uncertain findings…")
def human_review_node(state: LeaseState, config: RunnableConfig) -> dict:
    with SessionLocal() as db:
        pending = [
            str(f.id)
            for f in db.scalars(
                select(Finding).where(
                    Finding.contract_id == state["contract_id"], Finding.status == "pending_review"
                )
            )
        ]
    if pending:
        # pauses the run; POST /findings/{id}/review resumes it once nothing is pending
        interrupt({"contract_id": state["contract_id"], "pending_finding_ids": pending})
    return {"review_rounds": state.get("review_rounds", 0) + 1}


# --- 6. report ----------------------------------------------------------------------------


@node("report", 95, "Generating the report…")
def report_node(state: LeaseState, config: RunnableConfig) -> dict:
    with SessionLocal() as db:
        write_report(db, state["contract_id"], _usage(config), _today(config), state["document_id"])
    return {}


def write_report(
    db: Session, contract_id: str, usage: UsageLog, today: date, include_id: str | None = None
) -> None:
    contract = db.get(Contract, contract_id)
    docs, lease, by, terms = _contract_docs(db, contract_id, include_id)
    financial, _ = A.financial_analysis(terms, by["invoice"], today)
    stored = db.scalars(select(Finding).where(Finding.contract_id == contract.id)).all()
    active = [
        A.FindingDraft(
            kind=f.kind,
            severity=f.severity,
            basis=f.basis,
            title=f.title,
            description=f.description,
            evidence=f.evidence,
            amount=f.amount,
            annual_impact=f.annual_impact,
            due_date=f.due_date,
            requires_review=f.status == "pending_review",
        )
        for f in stored
        if f.status != "rejected"
    ]
    header = {
        "tenant_name": contract.tenant_name,
        "landlord_name": contract.landlord_name,
        "property_address": contract.property_address,
        "evidence": {k: lease.evidence(k) for k in ("tenant_name", "landlord_name", "property_address")}
        if lease
        else {},
    }
    contract.report = build_report(header, financial, active, usage, get_settings().llm_enabled)
    db.commit()


def analyze_contract(db: Session, contract_id: str, usage: UsageLog, today: date) -> bool:
    """Contract-level agents outside the graph (used when no paused run exists)."""
    docs, lease, by, terms = _contract_docs(db, contract_id, None)
    financial, fin = A.financial_analysis(terms, by["invoice"], today)
    risks = A.detect_risks(lease, by["amendment"], by["rent_adjustment_letter"], today, terms)
    contract = db.get(Contract, contract_id)
    stored = sync_findings(db, contract, A.verify(docs, fin + risks, contract.reference))
    pending = any(f.status == "pending_review" for f in stored)
    contract.terms, contract.financial = _jsonable(terms), _jsonable(financial)
    contract.review_status = "needs_review" if pending else "clear"
    db.commit()
    write_report(db, contract_id, usage, today)
    return pending


# --- terminal nodes ---------------------------------------------------------------------


@node("finalize", 99, "Finishing…")
def finalize(state: LeaseState, config: RunnableConfig) -> dict:
    outcome = (
        "unlinked"
        if not state.get("contract_id")
        else ("reviewed" if state.get("review_rounds") else "analyzed")
    )
    fields = state.get("fields") or {}
    doc_review = any(
        fields.get(n, {}).get("validation_status") != "verified"
        for n in A.CRITICAL.get(state.get("doc_type", ""), ())
    )
    with SessionLocal() as db:
        doc = db.get(Document, state["document_id"])
        doc.status = "needs_review" if outcome == "unlinked" or doc_review else "analyzed"
        doc.progress = 100
        doc.progress_message = {
            "unlinked": "Analysed, but no matching contract was found. Upload the rental agreement first or choose a contract.",
        }.get(
            outcome,
            "Analysis complete." if not doc_review else "Analysed. Some values could not be verified.",
        )
        doc.analyzed_at = datetime.now(UTC)
        db.commit()
    return {"outcome": outcome}


@node("ocr_required", 100, "Scanned document detected")
def ocr_required(state: LeaseState, config: RunnableConfig) -> dict:
    with SessionLocal() as db:
        doc = db.get(Document, state["document_id"])
        doc.status, doc.progress, doc.ocr_required = "ocr_required", 100, True
        doc.progress_message = (
            "This document is scanned (no text layer). OCR is required before it can "
            "be analysed; nothing was extracted or guessed."
        )
        db.commit()
    return {"outcome": "ocr_required"}


@node("unsupported", 100, "Unknown document type")
def unsupported(state: LeaseState, config: RunnableConfig) -> dict:
    with SessionLocal() as db:
        doc = db.get(Document, state["document_id"])
        doc.status, doc.progress = "needs_review", 100
        doc.progress_message = (
            "The document type could not be identified (supported: "
            + ", ".join(v for k, v in DOC_TYPE_LABELS.items() if k != "unknown")
            + ")."
        )
        db.commit()
    return {"outcome": "unsupported"}


def fail(state: LeaseState, config: RunnableConfig) -> dict:
    with SessionLocal() as db:
        doc = db.get(Document, state["document_id"])
        doc.status, doc.progress, doc.error = "failed", 100, state.get("error")
        doc.progress_message = "Analysis failed. " + (state.get("error") or "")[:250]
        db.commit()
    return {"outcome": "failed"}


def _route(next_node: str):
    def r(state: LeaseState) -> str:
        return "fail" if state.get("error") else next_node

    return r


# --- helpers ------------------------------------------------------------------------------


def _agree(spec: FieldSpec, a: VerifiedField, b: VerifiedField) -> bool:
    if spec.kind == "clause":
        return True
    if spec.kind == "text":
        x, y = str(a.value).lower(), str(b.value).lower()
        return x in y or y in x
    return a.value == b.value


def merge_fields(doc: Document, doc_type: str, pages: dict[int, str], rules: dict, llm: dict | None) -> dict:
    """Self-consistency between the deterministic and the LLM extractor."""
    fields = {}
    for spec in FIELDS_BY_TYPE[doc_type]:
        r = verify_field(spec, rules.get(spec.name), pages)
        lm = verify_field(spec, llm.get(spec.name), pages) if llm is not None else None
        chosen, method, conf, status, alts = r, "rules", 0.8, r.status, []
        if lm is not None:
            if lm.status == "verified" and r.status == "verified":
                if _agree(spec, lm, r):
                    chosen, method, conf, status = lm, "llm+rules", 1.0, "verified"
                else:
                    chosen, method, conf, status = (
                        VerifiedField(None, lm.page, lm.quote, "conflict"),
                        "llm+rules",
                        0.3,
                        "conflict",
                    )
                    alts = [
                        {"method": "llm", "value": serialize(lm.value), "page": lm.page, "quote": lm.quote},
                        {"method": "rules", "value": serialize(r.value), "page": r.page, "quote": r.quote},
                    ]
            elif lm.status == "verified":
                chosen, method, conf, status = lm, "llm", 0.85, "verified"
            elif r.status == "verified":
                chosen, method, conf, status = r, "rules", 0.8, "verified"
            else:
                chosen, method, conf, status = (
                    (lm if lm.status != "not_found" else r),
                    "llm",
                    0.0,
                    (lm.status if lm.status != "not_found" else r.status),
                )
        if status != "verified":
            conf = min(conf, 0.3)
        cand: Candidate | None = (llm or {}).get(spec.name) or rules.get(spec.name)
        fields[spec.name] = {
            "label": spec.label,
            "kind": spec.kind,
            "value": serialize(chosen.value) if status == "verified" else None,
            "page": chosen.page,
            "quote": chosen.quote,
            "validation_status": status,
            "reason": chosen.reason if status != "verified" else None,
            "rejected_value": cand.value if (status != "verified" and cand) else None,
            "confidence": conf,
            "method": method,
            "alternatives": alts,
            "source_document_id": str(doc.id),
            "source_document": doc.filename,
        }
    return fields


def _norm_addr(s: str | None) -> str:
    return "".join(
        ch for ch in (s or "").lower().replace("straße", "str").replace("strasse", "str") if ch.isalnum()
    )


def load_docs(db: Session, contract_id: str, include_id: str | None = None) -> list[A.Doc]:
    docs = db.scalars(
        select(Document).where(Document.contract_id == contract_id).order_by(Document.created_at)
    ).all()
    out = []
    for d in docs:
        # the latest successful extraction counts even while a re-run is in progress or after a
        # re-run failed; otherwise one failed re-analysis would silently drop the lease
        if not d.extraction:
            continue
        out.append(
            A.Doc(
                id=str(d.id),
                filename=d.filename,
                doc_type=d.doc_type or "unknown",
                fields=d.extraction.get("fields", {}),
                pages={p.page_number: p.text for p in d.pages},
                created_at=d.created_at.isoformat(),
                security_flags=d.security_flags or [],
            )
        )
    return out


def _status_map(stored: list[Finding], drafts: list[A.FindingDraft]) -> list[str]:
    by_fp = {f.fingerprint: f.status for f in stored}
    return [by_fp.get(d.fingerprint, "open") for d in drafts]


def _jsonable(obj):

    return json.loads(json.dumps(obj, default=str))


def sync_findings(db: Session, contract: Contract, drafts: list[A.FindingDraft]) -> list[Finding]:
    """Replace a contract's findings, keeping human review decisions (matched by fingerprint)."""
    existing = {
        f.fingerprint: f for f in db.scalars(select(Finding).where(Finding.contract_id == contract.id))
    }
    keep: list[Finding] = []
    seen = set()
    for d in drafts:
        fp = d.fingerprint
        if fp in seen:
            continue
        seen.add(fp)
        f = existing.pop(fp, None) or Finding(
            tenant_id=contract.tenant_id, contract_id=contract.id, fingerprint=fp
        )
        f.kind, f.severity, f.basis, f.title, f.description = (
            d.kind,
            d.severity,
            d.basis,
            d.title,
            d.description,
        )
        f.amount, f.annual_impact, f.due_date, f.confidence = (
            d.amount,
            d.annual_impact,
            d.due_date,
            d.confidence,
        )
        f.evidence, f.data, f.requires_review = _jsonable(d.evidence), _jsonable(d.data), d.requires_review
        f.document_id = d.document_id
        if f.status not in ("approved", "rejected"):
            f.status = "pending_review" if d.requires_review else "open"
        db.add(f)
        keep.append(f)
    for stale in existing.values():
        db.delete(stale)
    db.flush()
    return keep


# --- graph ----------------------------------------------------------------------------------


def build_graph(checkpointer=None):
    g = StateGraph(LeaseState)
    for name, fn in [
        ("document_classification", classification_node),
        ("text_extraction", text_extraction_node),
        ("contract_extraction", contract_extraction_node),
        ("financial_analysis", financial_node),
        ("risk_detection", risk_node),
        ("verification", verification_node),
        ("human_review", human_review_node),
        ("report", report_node),
        ("finalize", finalize),
        ("ocr_required", ocr_required),
        ("unsupported", unsupported),
        ("fail", fail),
    ]:
        g.add_node(name, fn)
    g.add_edge(START, "document_classification")
    g.add_conditional_edges("document_classification", _route("text_extraction"), ["text_extraction", "fail"])
    g.add_conditional_edges(
        "text_extraction", route_after_text, ["contract_extraction", "ocr_required", "unsupported", "fail"]
    )
    g.add_conditional_edges(
        "contract_extraction",
        route_after_extraction,
        ["contract_extraction", "financial_analysis", "risk_detection", "finalize", "fail"],
    )
    g.add_edge(["financial_analysis", "risk_detection"], "verification")  # join
    g.add_conditional_edges("verification", route_after_verification, ["report", "human_review", "fail"])
    g.add_conditional_edges("human_review", _route("verification"), ["verification", "fail"])
    g.add_conditional_edges("report", _route("finalize"), ["finalize", "fail"])
    for terminal in ("finalize", "ocr_required", "unsupported", "fail"):
        g.add_edge(terminal, END)
    return g.compile(checkpointer=checkpointer)


_GRAPH = None


def get_graph():
    global _GRAPH
    if _GRAPH is None:
        from app.agents.checkpoint import get_checkpointer

        _GRAPH = build_graph(get_checkpointer())
    return _GRAPH


def _record(db: Session, run: AnalysisRun, state: dict, usage: UsageLog, started: float) -> AnalysisRun:
    doc = db.get(Document, run.document_id)
    paused = bool(state.get("__interrupt__"))
    run.contract_id = doc.contract_id
    run.trace = state.get("trace", [])
    run.status = "awaiting_review" if paused else state.get("outcome", "analyzed")
    run.error = state.get("error")
    run.latency_ms = (run.latency_ms or 0) + int((time.perf_counter() - started) * 1000)
    run.finished_at = None if paused else datetime.now(UTC)
    if paused:
        n = len(state["__interrupt__"][0].value.get("pending_finding_ids", []))
        doc.status, doc.progress = "needs_review", 90
        doc.progress_message = f"Waiting for human review: {n} finding(s) need a decision before the report."
    for c in usage.calls:
        db.add(
            LLMCall(
                tenant_id=doc.tenant_id,
                document_id=doc.id,
                contract_id=doc.contract_id,
                node=c.node,
                model=c.model,
                prompt_tokens=c.prompt_tokens,
                completion_tokens=c.completion_tokens,
                cost_usd=c.cost_usd,
                latency_ms=c.latency_ms,
                success=c.success,
            )
        )
    db.commit()
    return run


def run_document_analysis(db: Session, document_id: str, today: date | None = None) -> AnalysisRun:
    doc = db.get(Document, document_id)
    # an older run of this document that is still paused is superseded by the new one
    for old in db.scalars(
        select(AnalysisRun).where(AnalysisRun.document_id == doc.id, AnalysisRun.status == "awaiting_review")
    ):
        old.status = "superseded"
    run = AnalysisRun(tenant_id=doc.tenant_id, document_id=doc.id, contract_id=doc.contract_id)
    db.add(run)
    doc.status, doc.progress, doc.error = "processing", 5, None
    doc.progress_message = "Starting analysis…"
    db.commit()
    usage, started = UsageLog(), time.perf_counter()
    state = get_graph().invoke(
        {"document_id": str(doc.id), "trace": []},
        config={
            "configurable": {"thread_id": str(run.id), "usage": usage, "today": today},
            "run_name": f"analyze:{doc.filename}",
            "recursion_limit": 40,
        },
    )
    db.refresh(doc)
    return _record(db, run, state, usage, started)


def resume_after_review(db: Session, contract_id: str, today: date | None = None) -> list[AnalysisRun]:
    """Resume the newest run of this contract paused at human_review (it loops back to verification,
    which recomputes from the current documents). Older paused runs would replay stale state, so
    they are superseded instead."""
    runs = db.scalars(
        select(AnalysisRun)
        .where(AnalysisRun.contract_id == contract_id, AnalysisRun.status == "awaiting_review")
        .order_by(AnalysisRun.started_at)
    ).all()
    if not runs:
        return []
    for old in runs[:-1]:
        old.status, old.finished_at = "superseded", datetime.now(UTC)
        doc = db.get(Document, old.document_id)
        if doc and doc.status == "needs_review":
            doc.status, doc.progress = "analyzed", 100
            doc.progress_message = "Analysis complete (review resolved in a later run)."
    db.commit()
    runs = runs[-1:]
    for run in runs:
        usage, started = UsageLog(), time.perf_counter()
        state = get_graph().invoke(
            Command(resume={"reviewed": True}),
            config={
                "configurable": {"thread_id": str(run.id), "usage": usage, "today": today},
                "recursion_limit": 40,
            },
        )
        _record(db, run, state, usage, started)
    return list(runs)
