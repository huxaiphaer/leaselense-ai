"""Portfolio totals across all contracts of a tenant. Money is Decimal throughout."""

from dataclasses import dataclass
from decimal import Decimal

from app.models import Contract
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
