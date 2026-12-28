import uuid
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.graph import analyze_contract, resume_after_review
from app.api.deps import own_contract, own_finding
from app.assistant.chat import answer_question
from app.db import get_db
from app.models import Contract, Document, Finding, Tenant
from app.schemas import ChatRequest, ChatResponse, ContractDetail, ContractSummary, FindingOut, ReviewRequest
from app.security import get_tenant
from app.services.llm import UsageLog

router = APIRouter(prefix="/api/v1", tags=["contracts"])


def _summary(db: Session, c: Contract) -> dict:
    fin = c.financial or {}
    n_docs = db.scalar(select(func.count()).select_from(Document).where(Document.contract_id == c.id))
    risks = db.scalar(
        select(func.count())
        .select_from(Finding)
        .where(
            Finding.contract_id == c.id,
            Finding.kind.in_(["risk", "conflict", "security", "overpayment"]),
            Finding.status != "rejected",
        )
    )
    return dict(
        id=c.id,
        title=c.title or c.reference or "Contract",
        reference=c.reference,
        tenant_name=c.tenant_name,
        landlord_name=c.landlord_name,
        property_address=c.property_address,
        review_status=c.review_status,
        document_count=n_docs or 0,
        monthly_total=fin.get("current", {}).get("monthly_total"),
        potential_monthly_overpayment=fin.get("potential_monthly_overpayment"),
        open_risks=risks or 0,
        updated_at=c.updated_at,
    )


@router.get("/contracts", response_model=list[ContractSummary], tags=["contracts"])
def list_contracts(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Contract).where(Contract.tenant_id == tenant.id).order_by(Contract.created_at)
    ).all()
    return [_summary(db, c) for c in rows]


@router.get("/contracts/{contract_id}", response_model=ContractDetail)
def get_contract(contract_id: uuid.UUID, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    c = own_contract(db, tenant, contract_id)
    docs = sorted(c.documents, key=lambda d: d.created_at)
    lease = next((d for d in reversed(docs) if d.doc_type == "lease_agreement" and d.extraction), None)
    return ContractDetail(
        **_summary(db, c),
        terms=c.terms or {},
        financial=c.financial or {},
        report=c.report or {},
        documents=docs,
        fields=(lease.extraction.get("fields", {}) if lease else {}),
    )


@router.get("/contracts/{contract_id}/risks", response_model=list[FindingOut])
def get_risks(contract_id: uuid.UUID, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    c = own_contract(db, tenant, contract_id)
    order = {"high": 0, "medium": 1, "low": 2}
    rows = db.scalars(
        select(Finding).where(Finding.contract_id == c.id, Finding.tenant_id == tenant.id)
    ).all()
    return sorted(rows, key=lambda f: (order.get(f.severity, 3), f.due_date or "9999"))


@router.get("/contracts/{contract_id}/financial-analysis")
def get_financial(
    contract_id: uuid.UUID, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)
):
    c = own_contract(db, tenant, contract_id)
    findings = db.scalars(
        select(Finding).where(
            Finding.contract_id == c.id, Finding.kind.in_(["overpayment", "undercharge", "invoice_error"])
        )
    ).all()
    return {
        "contract_id": str(c.id),
        "terms": c.terms or {},
        **(c.financial or {}),
        "findings": [FindingOut.model_validate(f).model_dump(mode="json") for f in findings],
    }


@router.get("/contracts/{contract_id}/report")
def get_report(contract_id: uuid.UUID, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    c = own_contract(db, tenant, contract_id)
    return {"contract_id": str(c.id), "title": c.title, **(c.report or {})}


@router.post("/contracts/{contract_id}/chat", response_model=ChatResponse)
def chat(
    contract_id: uuid.UUID,
    body: ChatRequest,
    tenant: Tenant = Depends(get_tenant),
    db: Session = Depends(get_db),
):
    c = own_contract(db, tenant, contract_id)
    r = answer_question(db, c, body.question)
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


@router.post("/findings/{finding_id}/review", response_model=FindingOut, tags=["findings"])
def review_finding(
    finding_id: uuid.UUID,
    body: ReviewRequest,
    tenant: Tenant = Depends(get_tenant),
    db: Session = Depends(get_db),
):
    """Human-in-the-loop decision. When no finding of the contract is pending any more, the
    paused workflow run is resumed: it loops back to the Verification Agent and, with the
    evidence now sufficient, generates the report (rejected findings are excluded)."""
    f = own_finding(db, tenant, finding_id)
    f.status = "approved" if body.decision == "approve" else "rejected"
    f.review_note = body.note
    f.reviewed_at = datetime.now(UTC)
    db.commit()
    if f.contract_id:
        pending = db.scalar(
            select(func.count())
            .select_from(Finding)
            .where(Finding.contract_id == f.contract_id, Finding.status == "pending_review")
        )
        if not pending and not resume_after_review(db, str(f.contract_id)):
            analyze_contract(db, str(f.contract_id), UsageLog(), date.today())
    db.expire_all()
    f = own_finding(db, tenant, finding_id)
    return f
