from datetime import date
from decimal import Decimal

from app.models import Contract, Finding
from app.services.portfolio import PortfolioTotals


def dashboard_view(
    *,
    contracts: list[Contract],
    findings: list[Finding],
    totals: PortfolioTotals,
    documents_by_status: dict[str, int],
    llm_totals,
    average_run_ms,
    today: date,
) -> dict:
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
        "upcoming_deadlines": _deadlines(findings, today.isoformat()),
        "risk_breakdown": {
            s: sum(1 for f in findings if f.severity == s and f.kind != "overpayment")
            for s in ("high", "medium", "low")
        },
        "discrepancy_chart": _chart(contracts),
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


def _deadlines(findings: list[Finding], today: str) -> list[dict]:
    upcoming = sorted(
        (f for f in findings if f.kind == "deadline" and f.due_date and f.due_date >= today),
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
        for f in upcoming[:6]
    ]


def _chart(contracts: list[Contract]) -> list[dict]:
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
