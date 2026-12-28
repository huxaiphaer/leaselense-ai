"""Typed, deterministic calculation tools. Money is always Decimal, never float."""

from datetime import date
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from langchain_core.tools import tool
from pydantic import BaseModel

from app.tools.money import parse_amount, q

ZERO = Decimal("0.00")


def calculate_monthly_rent(base_rent: Decimal, service_charges: Decimal | None = None) -> Decimal:
    """Total monthly payment = base rent + service charge prepayment."""
    return q(Decimal(base_rent) + Decimal(service_charges or ZERO))


def calculate_annual_rent(monthly_amount: Decimal, months: int = 12) -> Decimal:
    return q(Decimal(monthly_amount) * months)


def calculate_rent_per_sqm(monthly_base_rent: Decimal, area_sqm: Decimal) -> Decimal | None:
    area = Decimal(area_sqm)
    if area <= 0:
        return None
    return q(Decimal(monthly_base_rent) / area)


class ChargeComparison(BaseModel):
    item: str
    expected: Decimal
    charged: Decimal
    difference: Decimal  # charged - expected; positive = tenant pays too much
    status: str  # match|overcharged|undercharged


def compare_service_charges(item: str, expected: Decimal, charged: Decimal) -> ChargeComparison:
    diff = q(Decimal(charged) - Decimal(expected))
    status = "match" if diff == ZERO else ("overcharged" if diff > 0 else "undercharged")
    return ChargeComparison(
        item=item, expected=q(expected), charged=q(charged), difference=diff, status=status
    )


class OverpaymentResult(BaseModel):
    comparisons: list[ChargeComparison]
    expected_total: Decimal
    charged_total: Decimal
    monthly_overpayment: Decimal
    annual_impact: Decimal


def detect_overpayments(expected: dict[str, Decimal], charged: dict[str, Decimal]) -> OverpaymentResult:
    """Compare each charged line with its contractual amount. Only items present on both sides
    are compared; the overpayment is the sum of positive differences."""
    comps = [
        compare_service_charges(item, expected[item], charged[item])
        for item in expected
        if item in charged and expected[item] is not None and charged[item] is not None
    ]
    over = q(sum((c.difference for c in comps if c.difference > 0), ZERO))
    exp_total = q(sum((c.expected for c in comps), ZERO))
    chg_total = q(sum((c.charged for c in comps), ZERO))
    return OverpaymentResult(
        comparisons=comps,
        expected_total=exp_total,
        charged_total=chg_total,
        monthly_overpayment=over,
        annual_impact=calculate_annual_rent(over),
    )


def calculate_notice_deadline(end_date: date, notice_months: int) -> date:
    """Latest day a termination notice must be received to end the lease on end_date.

    Example: end 31.12.2030 with 6 months' notice -> 30.06.2030 (end of the month six months
    before the end date). This is the arithmetic only; the contract wording governs."""
    deadline = end_date - relativedelta(months=notice_months)
    if (end_date + relativedelta(days=1)).day == 1:  # lease ends on a month end
        deadline = deadline + relativedelta(day=31)
    return deadline


# --- LangChain tool wrappers (used by agents; arguments arrive as strings from the model) ---


@tool
def monthly_rent_tool(base_rent: str, service_charges: str = "0") -> str:
    """Calculate total monthly rent from base rent and service charges (EUR)."""
    return str(calculate_monthly_rent(parse_amount(base_rent), parse_amount(service_charges)))


@tool
def annual_rent_tool(monthly_amount: str) -> str:
    """Calculate annual amount from a monthly amount (EUR)."""
    return str(calculate_annual_rent(parse_amount(monthly_amount)))


@tool
def rent_per_sqm_tool(monthly_base_rent: str, area_sqm: str) -> str:
    """Calculate monthly base rent per square metre (EUR/m²)."""
    return str(calculate_rent_per_sqm(parse_amount(monthly_base_rent), parse_amount(area_sqm)))


@tool
def notice_deadline_tool(end_date: str, notice_months: int) -> str:
    """Latest date (ISO) to give notice for a lease ending on end_date (ISO)."""
    return calculate_notice_deadline(date.fromisoformat(end_date), notice_months).isoformat()


FINANCE_TOOLS = [monthly_rent_tool, annual_rent_tool, rent_per_sqm_tool, notice_deadline_tool]
