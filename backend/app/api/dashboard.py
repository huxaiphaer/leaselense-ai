from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import AnalysisRun, Contract, Document, Finding, LLMCall, Tenant
from app.security import get_tenant
from app.tools.money import parse_amount

router = APIRouter(prefix="/api/v1", tags=["dashboard"])


def _dec(v) -> Decimal:
    return parse_amount(v) or Decimal("0.00")


@router.get("/dashboard")
def dashboard(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    contracts = db.scalars(select(Contract).where(Contract.tenant_id == tenant.id)).all()
    findings = db.scalars(
        select(Finding).where(Finding.tenant_id == tenant.id, Finding.status != "rejected")
    ).all()
    monthly = sum(
        (_dec((c.financial or {}).get("current", {}).get("monthly_total")) for c in contracts),
        Decimal("0.00"),
    )
    base = sum(
        (_dec((c.financial or {}).get("current", {}).get("monthly_base_rent")) for c in contracts),
        Decimal("0.00"),
    )
    area = sum(
        (_dec((c.financial or {}).get("current", {}).get("rental_area_sqm")) for c in contracts),
        Decimal("0.00"),
    )
    over = sum(
        (_dec((c.financial or {}).get("potential_monthly_overpayment")) for c in contracts), Decimal("0.00")
    )
    today = date.today().isoformat()
    deadlines = sorted(
        (f for f in findings if f.kind == "deadline" and f.due_date and f.due_date >= today),
        key=lambda f: f.due_date,
    )
    chart = []
    for c in contracts:
        for inv in (c.financial or {}).get("invoices", []):
            chart.append(
                {
                    "contract": c.title,
                    "period": inv["billing_period"][:7],
                    "invoice": inv["invoice_number"],
                    "expected": inv["expected_total"],
                    "charged": inv["charged_total"],
                    "overpayment": inv["monthly_overpayment"],
                }
            )
    docs_by_status = dict(
        db.execute(
            select(Document.status, func.count())
            .where(Document.tenant_id == tenant.id)
            .group_by(Document.status)
        ).all()
    )
    llm = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(LLMCall.prompt_tokens), 0),
            func.coalesce(func.sum(LLMCall.completion_tokens), 0),
            func.coalesce(func.sum(LLMCall.cost_usd), 0),
            func.coalesce(func.avg(LLMCall.latency_ms), 0),
        ).where(LLMCall.tenant_id == tenant.id)
    ).one()
    avg_run = db.scalar(select(func.avg(AnalysisRun.latency_ms)).where(AnalysisRun.tenant_id == tenant.id))
    return {
        "contracts_under_management": len(contracts),
        "total_monthly_rent": str(monthly),
        "annual_rental_expenditure": str(monthly * 12),
        "potential_monthly_overpayment": str(over),
        "projected_annual_overpayment": str(over * 12),
        "average_rent_per_sqm": str((base / area).quantize(Decimal("0.01"))) if area else None,
        "flagged_risks": sum(1 for f in findings if f.kind in ("risk", "conflict", "security")),
        "pending_reviews": sum(1 for f in findings if f.status == "pending_review"),
        "upcoming_deadlines": [
            {
                "id": str(f.id),
                "title": f.title,
                "due_date": f.due_date,
                "severity": f.severity,
                "contract_id": str(f.contract_id),
            }
            for f in deadlines[:6]
        ],
        "risk_breakdown": {
            s: sum(1 for f in findings if f.severity == s and f.kind != "overpayment")
            for s in ("high", "medium", "low")
        },
        "discrepancy_chart": chart,
        "documents_by_status": docs_by_status,
        "ai_usage": {
            "llm_calls": llm[0],
            "prompt_tokens": int(llm[1]),
            "completion_tokens": int(llm[2]),
            "cost_usd": str(round(Decimal(llm[3]), 6)),
            "avg_llm_latency_ms": int(llm[4]),
            "avg_analysis_ms": int(avg_run or 0),
        },
    }
