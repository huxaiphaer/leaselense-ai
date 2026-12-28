"""RAG contract assistant. Answers only from (a) verified facts computed by the analysis and
(b) retrieved document passages, always with citations. Says so when evidence is missing."""

import re
import time
from dataclasses import dataclass, field

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.analysis import eur
from app.agents.report import DISCLAIMER
from app.config import get_settings
from app.models import Contract, Finding, LLMCall
from app.security import neutralize, redact, wrap_untrusted
from app.services.llm import UsageLog, structured_call
from app.tools.money import amounts_in, parse_amount
from app.tools.search import ClauseHit, search_contract_clauses

INSUFFICIENT = (
    "I could not find enough evidence in your documents to answer this. "
    "Please check the original documents or upload the missing one."
)


@dataclass
class Source:
    id: str
    document_id: str | None
    document: str
    page: int | None
    quote: str
    kind: str  # fact|passage
    doc_type: str | None = None

    def public(self) -> dict:
        return {
            "id": self.id,
            "document_id": self.document_id,
            "document": self.document,
            "page": self.page,
            "quote": self.quote[:400],
            "kind": self.kind,
            "doc_type": self.doc_type,
        }


@dataclass
class ChatResult:
    answer: str
    citations: list[dict]
    insufficient_evidence: bool
    basis: str
    mode: str
    disclaimer: str = DISCLAIMER
    usage: dict = field(default_factory=dict)
    retrieval: dict = field(default_factory=dict)


class _LLMAnswer(BaseModel):
    answer: str = Field(description="Answer in the user's language, citing sources inline as [S1]")
    cited_sources: list[str] = Field(description="Ids of the sources used, e.g. ['S1','S3']")
    insufficient_evidence: bool
    contains_interpretation: bool = Field(description="True if the answer goes beyond quoting facts")


class _Sources:
    def __init__(self) -> None:
        self.items: list[Source] = []

    def add(self, ev: dict | None, kind: str = "fact") -> str | None:
        if not ev or not ev.get("quote"):
            return None
        for s in self.items:
            if s.document_id == ev.get("document_id") and s.page == ev.get("page") and s.quote == ev["quote"]:
                return s.id
        sid = f"S{len(self.items) + 1}"
        self.items.append(
            Source(
                sid,
                ev.get("document_id"),
                ev.get("document", ""),
                ev.get("page"),
                ev["quote"],
                kind,
                ev.get("doc_type"),
            )
        )
        return sid

    def hit(self, h: ClauseHit) -> str | None:
        sid = self.add(
            {
                "document_id": h.document_id,
                "document": h.document,
                "page": h.page,
                "quote": h.text,
                "doc_type": h.doc_type,
            },
            kind="passage",
        )
        for src in self.items:
            if src.id == sid:
                src.score = h.score
        return sid


def _cite(*ids: str | None) -> str:
    ids = [i for i in ids if i]
    return " " + "".join(f"[{i}]" for i in ids) if ids else ""


def _intent(q: str) -> str:
    q = q.lower()
    rules = [
        ("overcharge", r"overcharg|overpa|too much|zu viel|überzahl|ueberzahl|falsch berechnet"),
        ("terminate_early", r"early|vorzeitig|before the end|sonderkünd|break clause|terminate .*early"),
        ("expiry", r"expire|expiry|end date|when does .* end|ablauf|endet|laufzeit|kündigungsfrist|notice"),
        ("increase", r"increase|raise|erhöh|index|staffel|anpass"),
        ("maintenance", r"maint|repair|instand|reparatur|schönheits"),
        ("rent", r"monthly rent|current rent|how much .* rent|miete|pay each month|monthly payment"),
        ("review", r"review|which clauses|risk|risik|prüfen|problem"),
    ]
    for name, pat in rules:
        if re.search(pat, q):
            return name
    return "general"


def _deterministic(
    contract: Contract, findings: list[Finding], hits: list[ClauseHit], question: str, src: _Sources
) -> tuple[str, bool, str]:
    fin = contract.financial or {}
    cur = fin.get("current", {})
    terms = contract.terms or {}
    intent = _intent(question)
    lease_field = _lease_field_getter(contract)

    if intent == "rent" and cur.get("monthly_base_rent"):
        ev = cur.get("evidence", {})
        s1, s2 = src.add(ev.get("monthly_base_rent")), src.add(ev.get("monthly_service_charges"))
        txt = (
            f"Your contractual base rent in force on {cur['reference_date']} is "
            f"{eur(parse_amount(cur['monthly_base_rent']))}{_cite(s1)} plus "
            f"{eur(parse_amount(cur.get('monthly_service_charges')))} service charges{_cite(s2)}, "
            f"so the expected monthly payment is {eur(parse_amount(cur.get('monthly_total')))} (calculated)."
        )
        sup = [
            e
            for e in cur.get("superseded") or []
            if e.get("term", "monthly_base_rent") == "monthly_base_rent"
        ]
        if sup:
            old = sup[0]
            s0 = src.add(old.get("evidence"))
            txt += (
                f" The earlier figure of {eur(parse_amount(old['value']))}{_cite(s0)} was superseded "
                "by a later amendment."
            )
        return txt, False, "contractual_fact"
    if intent == "expiry":
        end = lease_field("end_date")
        dl = next((f for f in findings if f.kind == "deadline" and f.title.startswith("Termination")), None)
        if end:
            s1 = src.add(end["evidence"])
            txt = f"The fixed lease term ends on {end['value']}{_cite(s1)}."
            if dl:
                s2 = src.add(
                    next((e for e in dl.evidence if e.get("field") == "termination_notice_months"), None)
                )
                txt += (
                    f" Notice must be given by {dl.due_date} (calculated from the notice period{_cite(s2)})."
                )
            renew = lease_field("renewal_options")
            if renew:
                txt += f" A renewal option exists{_cite(src.add(renew['evidence']))}."
            return txt, False, "contractual_fact"
    if intent == "overcharge":
        overs = [f for f in findings if f.kind == "overpayment" and f.status != "rejected"]
        if overs:
            parts = []
            for f in overs:
                ids = [src.add(e) for e in f.evidence]
                parts.append(f"{f.description}{_cite(*ids)}")
            return "Possibly yes. " + " ".join(parts), False, "calculation"
        if fin.get("invoices"):
            return (
                (
                    "The analysed invoices match the contract terms in force for their periods; no "
                    "overpayment was found."
                ),
                False,
                "calculation",
            )
        return INSUFFICIENT + " No invoices have been analysed yet.", True, "contractual_fact"
    if intent == "increase":
        parts = []
        for name, label in (
            ("index_clause", "Index clause"),
            ("rent_increase_clause", "Rent increase clause"),
        ):
            f = lease_field(name)
            if f:
                parts.append(f'{label}: "{f["evidence"]["quote"][:220]}"{_cite(src.add(f["evidence"]))}')
        for e in (terms.get("timeline", {}).get("monthly_base_rent") or [])[1:]:
            parts.append(
                f"An amendment set the base rent to {eur(parse_amount(e['value']))} from "
                f"{e['effective_from']}{_cite(src.add(e.get('evidence')))}."
            )
        if parts:
            return (
                (
                    "According to your documents, the rent can change as follows. "
                    + " ".join(parts)
                    + " Whether a specific increase is valid depends on these clauses (interpretation)."
                ),
                False,
                "ai_interpretation",
            )
    if intent == "maintenance":
        f = lease_field("maintenance_responsibilities")
        if f:
            return (
                (f'Your lease says: "{f["evidence"]["quote"][:400]}"{_cite(src.add(f["evidence"]))}'),
                False,
                "contractual_fact",
            )
    if intent == "review":
        risky = [
            f
            for f in findings
            if f.kind in ("risk", "deadline", "conflict", "security") and f.status != "rejected"
        ]
        if risky:
            parts = [f"{f.title} ({f.severity}){_cite(*[src.add(e) for e in f.evidence])}" for f in risky]
            return "Clauses and items worth reviewing: " + "; ".join(parts) + ".", False, "ai_interpretation"
    if intent == "terminate_early":
        early = [
            h for h in hits if re.search(r"vorzeitig|sonderkündig|early termination|break", h.text, re.I)
        ]
        end = lease_field("end_date")
        if early:
            return (
                (
                    f'Your documents mention early termination: "{early[0].text[:300]}"{_cite(src.hit(early[0]))}'
                ),
                False,
                "contractual_fact",
            )
        if end:
            return (
                (
                    f"I found no early-termination right in your documents. The lease runs for a fixed term "
                    f"until {end['value']}{_cite(src.add(end['evidence']))}. Ending it earlier would normally "
                    "need the landlord's agreement (for example a termination agreement or a replacement "
                    "tenant). This is an interpretation, not legal advice."
                ),
                False,
                "ai_interpretation",
            )
    good = [h for h in hits if h.score >= get_settings().min_retrieval_score and not h.suspicious]
    if good:
        h = good[0]
        return (
            (
                f'The most relevant passage is in {h.document}, page {h.page}: "{h.text[:350]}"'
                f"{_cite(src.hit(h))}"
            ),
            False,
            "contractual_fact",
        )
    return INSUFFICIENT, True, "contractual_fact"


def _lease_field_getter(contract: Contract):
    """Lease fields for the assistant: the newest lease (as the analysis uses), with the end date
    taken from the terms timeline so an amendment that extends the lease is respected."""
    leases = sorted(
        (d for d in contract.documents if d.doc_type == "lease_agreement" and d.extraction),
        key=lambda d: d.created_at,
    )
    lease = leases[-1] if leases else None

    def get(name: str) -> dict | None:
        if name == "end_date" and contract.terms:
            from datetime import date

            from app.agents.analysis import term_at

            entry = term_at(contract.terms, "end_date", date.today())
            if entry and entry.get("evidence"):
                return {"value": entry["value"], "evidence": entry["evidence"]}
        if lease is None:
            return None
        f = lease.extraction.get("fields", {}).get(name)
        if not f or f.get("validation_status") != "verified":
            return None
        return {
            "value": f["value"],
            "evidence": {
                "document_id": str(lease.id),
                "document": lease.filename,
                "doc_type": "lease_agreement",
                "page": f["page"],
                "quote": f["quote"],
            },
        }

    return get


def answer_question(db: Session, contract: Contract, question: str) -> ChatResult:
    settings = get_settings()
    started = time.perf_counter()
    findings = db.scalars(
        select(Finding).where(Finding.contract_id == contract.id, Finding.tenant_id == contract.tenant_id)
    ).all()
    hits = search_contract_clauses(db, contract.tenant_id, question, contract.id, k=6)
    src = _Sources()
    usage = UsageLog()
    retrieval = {
        "vector_store": "PostgreSQL pgvector (HNSW, cosine)",
        "embeddings": settings.embedding_model if settings.use_remote_embeddings else "hash (offline)",
        "passages": [{"document": h.document, "page": h.page, "score": h.score} for h in hits],
    }

    if settings.llm_enabled:
        result = _llm_answer(contract, findings, hits, question, src, usage)
        if result is not None:
            result.usage = _usage(db, contract, usage, started)
            result.retrieval = retrieval
            return result
        src = _Sources()  # fall back cleanly
    text, insufficient, basis = _deterministic(contract, findings, hits, question, src)
    cited = re.findall(r"\[(S\d+)\]", text)
    return ChatResult(
        answer=text,
        citations=[s.public() for s in src.items if s.id in cited],
        insufficient_evidence=insufficient,
        basis=basis,
        mode="deterministic",
        usage=_usage(db, contract, usage, started),
        retrieval=retrieval,
    )


def _llm_answer(contract, findings, hits, question, src: _Sources, usage: UsageLog) -> ChatResult | None:
    fin = contract.financial or {}
    cur = fin.get("current", {})
    facts = []
    if cur.get("monthly_base_rent"):
        ev = cur.get("evidence", {})
        facts.append(
            f"Base rent in force on {cur['reference_date']}: {cur['monthly_base_rent']} EUR "
            f"[{src.add(ev.get('monthly_base_rent'))}]; service charges "
            f"{cur.get('monthly_service_charges')} EUR [{src.add(ev.get('monthly_service_charges'))}]; "
            f"expected monthly total {cur.get('monthly_total')} EUR (calculated)."
        )
        for old in cur.get("superseded") or []:
            facts.append(
                f"SUPERSEDED (no longer valid) {old.get('term', 'term')}: {old['value']} from {old['effective_from']} "
                f"[{src.add(old.get('evidence'))}]"
            )
    for f in findings:
        if f.status == "rejected":
            continue
        ids = ",".join(filter(None, (src.add(e) for e in f.evidence)))
        facts.append(f"Finding ({f.basis}, {f.status}): {f.title}. {f.description} [{ids}]")
    lease_get = _lease_field_getter(contract)
    for name in ("end_date", "termination_notice_months", "start_date"):
        v = lease_get(name)
        if v:
            facts.append(f"Lease {name}: {v['value']} [{src.add(v['evidence'])}]")
    passages = []
    for h in hits:
        if h.score < get_settings().min_retrieval_score:
            continue
        sid = src.hit(h)
        label = f"{sid} | {h.document} | type={h.doc_type} | page {h.page}"
        passages.append(wrap_untrusted(redact(neutralize(h.text)), label))
    if not facts and not passages:
        return ChatResult(INSUFFICIENT, [], True, "contractual_fact", "llm")
    prompt = (
        "Answer the tenant's question using ONLY the facts and passages below. Cite every statement "
        "with source ids like [S2]. Amendments supersede earlier contract terms from their effective "
        "date; never present a superseded value as current. Distinguish contractual facts from your "
        "interpretation and do not give legal advice. If the sources do not answer the question, set "
        "insufficient_evidence=true and say so. Write the answer in the same language as the "
        "QUESTION (English question -> English answer), regardless of the documents' language.\n\n"
        "VERIFIED FACTS:\n"
        + "\n".join(facts)
        + "\n\nPASSAGES:\n"
        + "\n\n".join(passages)
        + f"\n\nQUESTION: {question[:1000]}"
    )
    try:
        out = structured_call(_LLMAnswer, prompt, node="chat", usage=usage)
    except Exception:  # noqa: BLE001 - deterministic fallback
        return None
    # normalise "[S1, S3]" to "[S1][S3]" so every citation renders as a link
    out.answer = re.sub(
        r"\[(S\d+(?:\s*,\s*S\d+)+)\]",
        lambda m: "".join(f"[{x.strip()}]" for x in m.group(1).split(",")),
        out.answer,
    )
    valid = {s.id for s in src.items}
    cited = sorted(
        {c for c in [*out.cited_sources, *re.findall(r"\[(S\d+)\]", out.answer)] if c in valid},
        key=lambda x: int(x[1:]),
    )
    answer_amounts = amounts_in(re.sub(r"\[S\d+\]", "", out.answer))
    # figures may only come from the facts and passages, never from the question itself
    allowed = set(amounts_in("\n".join(facts) + "\n".join(passages)))
    superseded = {a for e in cur.get("superseded") or [] for a in amounts_in(str(e.get("value")))}
    current_allowed = allowed - superseded
    mentions_supersession = re.search(
        r"supersed|replac|earlier|previous|no longer|ersetzt|vorher|bisher|\balte[nr]?\b", out.answer, re.I
    )
    numbers_ok = all(
        a in current_allowed or (a in superseded and mentions_supersession) for a in answer_amounts
    )
    if out.insufficient_evidence:
        return ChatResult(
            out.answer if (out.answer and numbers_ok) else INSUFFICIENT,
            [s.public() for s in src.items if s.id in cited],
            True,
            "contractual_fact",
            "llm",
        )
    if not cited:
        return ChatResult(
            INSUFFICIENT + " (The model's answer had no valid citation and was withheld.)",
            [],
            True,
            "contractual_fact",
            "llm",
        )
    if not numbers_ok:
        return None  # a figure not present in any source (or a superseded one shown as current)
    return ChatResult(
        out.answer,
        [s.public() for s in src.items if s.id in cited],
        False,
        "ai_interpretation" if out.contains_interpretation else "contractual_fact",
        "llm",
    )


def _usage(db: Session, contract: Contract, usage: UsageLog, started: float) -> dict:
    for c in usage.calls:
        db.add(
            LLMCall(
                tenant_id=contract.tenant_id,
                contract_id=contract.id,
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
    return {
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "prompt_tokens": sum(c.prompt_tokens for c in usage.calls),
        "completion_tokens": sum(c.completion_tokens for c in usage.calls),
        "cost_usd": str(sum((c.cost_usd for c in usage.calls), start=0)),
        "llm_calls": len(usage.calls),
    }
