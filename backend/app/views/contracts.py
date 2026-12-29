from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.controllers import contracts as controller
from app.db import get_db
from app.models import Contract, Finding, Tenant
from app.schemas import (
    ChatRequest,
    ChatResponse,
    ContractDetail,
    ContractSummary,
    FindingOut,
    ReviewRequest,
)
from app.security import get_tenant
from app.views.dependencies import own_contract, own_finding

router = APIRouter(prefix="/api/v1", tags=["contracts"])


@router.get("/contracts", response_model=list[ContractSummary], tags=["contracts"])
def list_contracts(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    return controller.summaries(db, tenant.id)


@router.get("/contracts/{contract_id}", response_model=ContractDetail)
def get_contract(contract: Contract = Depends(own_contract), db: Session = Depends(get_db)):
    return controller.detail(db, contract)


@router.get("/contracts/{contract_id}/risks", response_model=list[FindingOut])
def get_risks(contract: Contract = Depends(own_contract), db: Session = Depends(get_db)):
    return controller.risks(db, contract)


@router.get("/contracts/{contract_id}/financial-analysis")
def get_financial(contract: Contract = Depends(own_contract), db: Session = Depends(get_db)):
    return controller.financial_analysis(db, contract)


@router.get("/contracts/{contract_id}/report")
def get_report(contract: Contract = Depends(own_contract)):
    return controller.report(contract)


@router.post("/contracts/{contract_id}/chat", response_model=ChatResponse)
def chat(body: ChatRequest, contract: Contract = Depends(own_contract), db: Session = Depends(get_db)):
    return controller.chat(db, contract, body.question)


@router.post("/findings/{finding_id}/review", response_model=FindingOut, tags=["findings"])
def review_finding(
    body: ReviewRequest, finding: Finding = Depends(own_finding), db: Session = Depends(get_db)
):
    """Human-in-the-loop decision. When no finding of the contract is pending any more, the
    paused workflow run is resumed: it loops back to the Verification Agent and, with the
    evidence now sufficient, generates the report (rejected findings are excluded)."""
    return controller.review(db, finding, approved=body.decision == "approve", note=body.note)
