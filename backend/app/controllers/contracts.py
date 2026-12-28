from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.assistant.chat import answer_question
from app.controllers.dependencies import own_contract, own_finding
from app.db import get_db
from app.models import Contract, Finding, Tenant, queries
from app.security import get_tenant
from app.services.analysis import record_review
from app.views import contracts as views
from app.views.schemas import (
    ChatRequest,
    ChatResponse,
    ContractDetail,
    ContractSummary,
    FindingOut,
    ReviewRequest,
)

router = APIRouter(prefix="/api/v1", tags=["contracts"])


@router.get("/contracts", response_model=list[ContractSummary], tags=["contracts"])
def list_contracts(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    contracts = queries.list_contracts(db, tenant.id)
    return [views.contract_summary(c, *queries.contract_counts(db, c)) for c in contracts]


@router.get("/contracts/{contract_id}", response_model=ContractDetail)
def get_contract(contract: Contract = Depends(own_contract), db: Session = Depends(get_db)):
    return views.contract_detail(contract, *queries.contract_counts(db, contract))


@router.get("/contracts/{contract_id}/risks", response_model=list[FindingOut])
def get_risks(contract: Contract = Depends(own_contract), db: Session = Depends(get_db)):
    return views.risks_by_urgency(queries.contract_findings(db, contract))


@router.get("/contracts/{contract_id}/financial-analysis")
def get_financial(contract: Contract = Depends(own_contract), db: Session = Depends(get_db)):
    findings = queries.contract_findings(db, contract, queries.INVOICE_KINDS)
    return views.financial_analysis(contract, findings)


@router.get("/contracts/{contract_id}/report")
def get_report(contract: Contract = Depends(own_contract)):
    return views.contract_report(contract)


@router.post("/contracts/{contract_id}/chat", response_model=ChatResponse)
def chat(body: ChatRequest, contract: Contract = Depends(own_contract), db: Session = Depends(get_db)):
    return views.chat_answer(answer_question(db, contract, body.question))


@router.post("/findings/{finding_id}/review", response_model=FindingOut, tags=["findings"])
def review_finding(
    body: ReviewRequest, finding: Finding = Depends(own_finding), db: Session = Depends(get_db)
):
    """Human-in-the-loop decision. When no finding of the contract is pending any more, the
    paused workflow run is resumed: it loops back to the Verification Agent and, with the
    evidence now sufficient, generates the report (rejected findings are excluded)."""
    finding_id, tenant_id = finding.id, finding.tenant_id
    record_review(db, finding, approved=body.decision == "approve", note=body.note)
    # the resumed workflow may have rewritten the row
    return own_finding(finding_id, db.get_one(Tenant, tenant_id), db)
