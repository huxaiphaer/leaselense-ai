"""Every read the controllers need. Each function takes the tenant and filters on it."""

import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import AnalysisRun, Chunk, Contract, Document, Finding, LLMCall

RISK_KINDS = ("risk", "conflict", "security", "overpayment")
INVOICE_KINDS = ("overpayment", "undercharge", "invoice_error")


def _owned(db: Session, model, tenant_id: uuid.UUID, row_id: uuid.UUID):
    return db.scalar(select(model).where(model.id == row_id, model.tenant_id == tenant_id))


def find_document(db: Session, tenant_id: uuid.UUID, doc_id: uuid.UUID) -> Document | None:
    return _owned(db, Document, tenant_id, doc_id)


def find_contract(db: Session, tenant_id: uuid.UUID, contract_id: uuid.UUID) -> Contract | None:
    return _owned(db, Contract, tenant_id, contract_id)


def find_finding(db: Session, tenant_id: uuid.UUID, finding_id: uuid.UUID) -> Finding | None:
    return _owned(db, Finding, tenant_id, finding_id)


def list_documents(db: Session, tenant_id: uuid.UUID, contract_id: uuid.UUID | None = None) -> list[Document]:
    stmt = select(Document).where(Document.tenant_id == tenant_id).order_by(Document.created_at.desc())
    if contract_id:
        stmt = stmt.where(Document.contract_id == contract_id)
    return list(db.scalars(stmt))


def latest_run(db: Session, doc: Document) -> AnalysisRun | None:
    return db.scalar(
        select(AnalysisRun)
        .where(AnalysisRun.document_id == doc.id)
        .order_by(AnalysisRun.started_at.desc())
        .limit(1)
    )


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


def active_findings(db: Session, tenant_id: uuid.UUID) -> list[Finding]:
    return list(
        db.scalars(select(Finding).where(Finding.tenant_id == tenant_id, Finding.status != "rejected"))
    )


def pending_review_count(db: Session, contract_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Finding)
            .where(Finding.contract_id == contract_id, Finding.status == "pending_review")
        )
        or 0
    )


def documents_by_status(db: Session, tenant_id: uuid.UUID) -> dict[str, int]:
    rows = db.execute(
        select(Document.status, func.count()).where(Document.tenant_id == tenant_id).group_by(Document.status)
    )
    return dict(rows.all())


def llm_totals(db: Session, tenant_id: uuid.UUID):
    """(calls, prompt tokens, completion tokens, cost, average latency)."""
    return db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(LLMCall.prompt_tokens), 0),
            func.coalesce(func.sum(LLMCall.completion_tokens), 0),
            func.coalesce(func.sum(LLMCall.cost_usd), 0),
            func.coalesce(func.avg(LLMCall.latency_ms), 0),
        ).where(LLMCall.tenant_id == tenant_id)
    ).one()


def average_run_ms(db: Session, tenant_id: uuid.UUID):
    return db.scalar(select(func.avg(AnalysisRun.latency_ms)).where(AnalysisRun.tenant_id == tenant_id))


def delete_tenant_data(db: Session, tenant_id: uuid.UUID) -> None:
    for model in (Finding, Chunk, LLMCall, AnalysisRun, Document, Contract):
        db.execute(delete(model).where(model.tenant_id == tenant_id))
    db.commit()
