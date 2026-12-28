from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Tenant, queries
from app.security import get_tenant
from app.services.portfolio import portfolio_totals
from app.views.dashboard import dashboard_view

router = APIRouter(prefix="/api/v1", tags=["dashboard"])


@router.get("/dashboard")
def dashboard(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    contracts = queries.list_contracts(db, tenant.id)
    return dashboard_view(
        contracts=contracts,
        findings=queries.active_findings(db, tenant.id),
        totals=portfolio_totals(contracts),
        documents_by_status=queries.documents_by_status(db, tenant.id),
        llm_totals=queries.llm_totals(db, tenant.id),
        average_run_ms=queries.average_run_ms(db, tenant.id),
        today=date.today(),
    )
