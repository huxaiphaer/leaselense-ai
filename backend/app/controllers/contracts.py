"""Contracts, their findings, the assistant chat and the human review of findings."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.assistant.chat import answer_question
from app.controllers.errors import NotFound
from app.models import Contract, Document, Finding
from app.schemas import ChatResponse, ContractDetail, ContractSummary, FindingOut
from app.services.analysis import record_review

RISK_KINDS = ("risk", "conflict", "security", "overpayment")
INVOICE_KINDS = ("overpayment", "undercharge", "invoice_error")
_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


# --- queries -------------------------------------------------------------------------------------


def get_contract(db: Session, tenant_id: uuid.UUID, contract_id: uuid.UUID) -> Contract:
    contract = db.scalar(select(Contract).where(Contract.id == contract_id, Contract.tenant_id == tenant_id))
    if contract is None:
        raise NotFound("Contract")
    return contract


def get_finding(db: Session, tenant_id: uuid.UUID, finding_id: uuid.UUID) -> Finding:
    finding = db.scalar(select(Finding).where(Finding.id == finding_id, Finding.tenant_id == tenant_id))
    if finding is None:
        raise NotFound("Finding")
    return finding


def list_contracts(db: Session, tenant_id: uuid.UUID) -> list[Contract]:
    return list(
        db.scalars(select(Contract).where(Contract.tenant_id == tenant_id).order_by(Contract.created_at))
    )


def contract_counts(db: Session, contract: Contract) -> tuple[int, int]:
    """(documents, open risks) of one contract."""
    documents = db.scalar(
        select(func.count()).select_from(Document).where(Document.contract_id == contract.id)
    )
    risks = db.scalar(
        select(func.count())
        .select_from(Finding)
        .where(
            Finding.contract_id == contract.id,
            Finding.kind.in_(RISK_KINDS),
            Finding.status != "rejected",
        )
    )
    return documents or 0, risks or 0


def contract_findings(db: Session, contract: Contract, kinds: tuple[str, ...] | None = None) -> list[Finding]:
    stmt = select(Finding).where(Finding.contract_id == contract.id, Finding.tenant_id == contract.tenant_id)
    if kinds:
        stmt = stmt.where(Finding.kind.in_(kinds))
    return list(db.scalars(stmt))


# --- responses -----------------------------------------------------------------------------------


def contract_summary(c: Contract, documents: int, open_risks: int) -> ContractSummary:
    financial = c.financial or {}
    return ContractSummary(
        id=c.id,
        title=c.title or c.reference or "Contract",
        reference=c.reference,
        tenant_name=c.tenant_name,
        landlord_name=c.landlord_name,
        property_address=c.property_address,
        review_status=c.review_status,
        document_count=documents,
        monthly_total=financial.get("current", {}).get("monthly_total"),
        potential_monthly_overpayment=financial.get("potential_monthly_overpayment"),
        open_risks=open_risks,
        updated_at=c.updated_at,
    )


def summaries(db: Session, tenant_id: uuid.UUID) -> list[ContractSummary]:
    return [contract_summary(c, *contract_counts(db, c)) for c in list_contracts(db, tenant_id)]


def detail(db: Session, c: Contract) -> ContractDetail:
    docs = sorted(c.documents, key=lambda d: d.created_at)
    lease = next((d for d in reversed(docs) if d.doc_type == "lease_agreement" and d.extraction), None)
    return ContractDetail(
        **contract_summary(c, *contract_counts(db, c)).model_dump(),
        terms=c.terms or {},
        financial=c.financial or {},
        report=c.report or {},
        documents=docs,
        fields=lease.extraction.get("fields", {}) if lease else {},
    )


def risks_by_urgency(findings: list[Finding]) -> list[Finding]:
    return sorted(findings, key=lambda f: (_SEVERITY_ORDER.get(f.severity, 3), f.due_date or "9999"))


def risks(db: Session, c: Contract) -> list[Finding]:
    return risks_by_urgency(contract_findings(db, c))


def financial_analysis(db: Session, c: Contract) -> dict:
    findings = contract_findings(db, c, INVOICE_KINDS)
    return {
        "contract_id": str(c.id),
        "terms": c.terms or {},
        **(c.financial or {}),
        "findings": [FindingOut.model_validate(f).model_dump(mode="json") for f in findings],
    }


def report(c: Contract) -> dict:
    return {"contract_id": str(c.id), "title": c.title, **(c.report or {})}


def chat(db: Session, c: Contract, question: str) -> ChatResponse:
    r = answer_question(db, c, question)
    return ChatResponse(
        answer=r.answer,
        citations=r.citations,
        insufficient_evidence=r.insufficient_evidence,
        basis=r.basis,
        mode=r.mode,
        disclaimer=r.disclaimer,
        usage=r.usage,
        retrieval=r.retrieval,
    )


def review(db: Session, finding: Finding, *, approved: bool, note: str | None) -> Finding:
    """Human-in-the-loop decision. When no finding of the contract is pending any more, the paused
    workflow resumes, loops back to verification and writes the report (rejected findings excluded)."""
    finding_id, tenant_id = finding.id, finding.tenant_id
    record_review(db, finding, approved=approved, note=note)
    return get_finding(db, tenant_id, finding_id)  # the resumed workflow may have rewritten the row
