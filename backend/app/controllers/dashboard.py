"""Portfolio dashboard: totals across all contracts of a tenant. Money is Decimal throughout."""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.controllers.contracts import list_contracts
from app.models import AnalysisRun, Contract, Document, Finding, LLMCall
from app.tools.money import parse_amount

ZERO = Decimal("0.00")


@dataclass(frozen=True)
class PortfolioTotals:
    monthly_rent: Decimal
    monthly_overpayment: Decimal
    rent_per_sqm: Decimal | None

    @property
    def annual_rent(self) -> Decimal:
        return self.monthly_rent * 12

    @property
    def annual_overpayment(self) -> Decimal:
        return self.monthly_overpayment * 12


# --- queries -------------------------------------------------------------------------------------


def active_findings(db: Session, tenant_id: uuid.UUID) -> list[Finding]:
    return list(
        db.scalars(select(Finding).where(Finding.tenant_id == tenant_id, Finding.status != "rejected"))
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


# --- calculations --------------------------------------------------------------------------------


def portfolio_totals(contracts: list[Contract]) -> PortfolioTotals:
    figures = [c.financial or {} for c in contracts]

    def total(key: str) -> Decimal:
        return sum((parse_amount(f.get("current", {}).get(key)) or ZERO for f in figures), ZERO)

    base, area = total("monthly_base_rent"), total("rental_area_sqm")
    return PortfolioTotals(
        monthly_rent=total("monthly_total"),
        monthly_overpayment=sum(
            (parse_amount(f.get("potential_monthly_overpayment")) or ZERO for f in figures), ZERO
        ),
        rent_per_sqm=(base / area).quantize(Decimal("0.01")) if area else None,
    )


def upcoming_deadlines(findings: list[Finding], today: date, limit: int = 6) -> list[dict]:
    upcoming = sorted(
        (f for f in findings if f.kind == "deadline" and f.due_date and f.due_date >= today.isoformat()),
        key=lambda f: f.due_date,
    )
    return [
        {
            "id": str(f.id),
            "title": f.title,
            "due_date": f.due_date,
            "severity": f.severity,
            "contract_id": str(f.contract_id),
        }
        for f in upcoming[:limit]
    ]


def discrepancy_chart(contracts: list[Contract]) -> list[dict]:
    return [
        {
            "contract": c.title,
            "period": inv["billing_period"][:7],
            "invoice": inv["invoice_number"],
            "expected": inv["expected_total"],
            "charged": inv["charged_total"],
            "overpayment": inv["monthly_overpayment"],
        }
        for c in contracts
        for inv in (c.financial or {}).get("invoices", [])
    ]


def summarize(
    *,
    contracts: list[Contract],
    findings: list[Finding],
    documents_by_status: dict[str, int],
    llm_totals,
    average_run_ms,
    today: date,
) -> dict:
    """The dashboard from already loaded rows: pure, so it is tested without a database."""
    totals = portfolio_totals(contracts)
    calls, prompt_tokens, completion_tokens, cost, latency = llm_totals
    return {
        "contracts_under_management": len(contracts),
        "total_monthly_rent": str(totals.monthly_rent),
        "annual_rental_expenditure": str(totals.annual_rent),
        "potential_monthly_overpayment": str(totals.monthly_overpayment),
        "projected_annual_overpayment": str(totals.annual_overpayment),
        "average_rent_per_sqm": None if totals.rent_per_sqm is None else str(totals.rent_per_sqm),
        "flagged_risks": sum(1 for f in findings if f.kind in ("risk", "conflict", "security")),
        "pending_reviews": sum(1 for f in findings if f.status == "pending_review"),
        "upcoming_deadlines": upcoming_deadlines(findings, today),
        "risk_breakdown": {
            s: sum(1 for f in findings if f.severity == s and f.kind != "overpayment")
            for s in ("high", "medium", "low")
        },
        "discrepancy_chart": discrepancy_chart(contracts),
        "documents_by_status": documents_by_status,
        "ai_usage": {
            "llm_calls": calls,
            "prompt_tokens": int(prompt_tokens),
            "completion_tokens": int(completion_tokens),
            "cost_usd": str(round(Decimal(cost), 6)),
            "avg_llm_latency_ms": int(latency),
            "avg_analysis_ms": int(average_run_ms or 0),
        },
    }


def dashboard(db: Session, tenant_id: uuid.UUID, today: date) -> dict:
    return summarize(
        contracts=list_contracts(db, tenant_id),
        findings=active_findings(db, tenant_id),
        documents_by_status=documents_by_status(db, tenant_id),
        llm_totals=llm_totals(db, tenant_id),
        average_run_ms=average_run_ms(db, tenant_id),
        today=today,
    )
