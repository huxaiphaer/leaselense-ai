from datetime import date
from decimal import Decimal

import pytest

from app.tools.finance import (
    calculate_annual_rent,
    calculate_monthly_rent,
    calculate_notice_deadline,
    calculate_rent_per_sqm,
    compare_service_charges,
    detect_overpayments,
    monthly_rent_tool,
)
from app.tools.money import amounts_in, dates_in, month_in, parse_amount, parse_date


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("2.500,00 €", "2500.00"),
        ("€2,500.00", "2500.00"),
        ("EUR 1,870.00", "1870.00"),
        ("2500", "2500.00"),
        ("350,00 €", "350.00"),
        ("2.700", "2700.00"),
        ("12,5", "12.50"),
        ("1.234.567,89 EUR", "1234567.89"),
        ("no number", None),
    ],
)
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == (Decimal(expected) if expected else None)


def test_amounts_in_ignores_years_glued_to_amounts():
    text = "Grundmiete Februar 2027            2.800,00 €"
    assert Decimal("2800.00") in amounts_in(text)


def test_dates_german_english_iso():
    assert parse_date("01.01.2026") == date(2026, 1, 1)
    assert parse_date("1 March 2025") == date(2025, 3, 1)
    assert parse_date("March 1, 2025") == date(2025, 3, 1)
    assert parse_date("2027-02-01") == date(2027, 2, 1)
    assert month_in("Leistungszeitraum: Februar 2027") == date(2027, 2, 1)
    assert dates_in("beginnt am 01.01.2026 und endet am 31.12.2030") == [date(2026, 1, 1), date(2030, 12, 31)]


def test_rent_calculations_are_exact_decimals():
    monthly = calculate_monthly_rent(Decimal("2700.00"), Decimal("350.00"))
    assert monthly == Decimal("3050.00") and isinstance(monthly, Decimal)
    assert calculate_annual_rent(monthly) == Decimal("36600.00")
    assert calculate_rent_per_sqm(Decimal("2700"), Decimal("120")) == Decimal("22.50")
    assert calculate_rent_per_sqm(Decimal("2700"), Decimal("0")) is None
    # classic float trap: 0.1 + 0.2
    assert calculate_monthly_rent(Decimal("0.10"), Decimal("0.20")) == Decimal("0.30")


def test_detect_overpayments_demo_numbers():
    r = detect_overpayments(
        {"Base rent": Decimal("2700"), "Service charges": Decimal("350")},
        {"Base rent": Decimal("2800"), "Service charges": Decimal("350")},
    )
    assert r.expected_total == Decimal("3050.00")
    assert r.charged_total == Decimal("3150.00")
    assert r.monthly_overpayment == Decimal("100.00")
    assert r.annual_impact == Decimal("1200.00")


def test_undercharge_is_not_counted_as_overpayment():
    r = detect_overpayments({"Base rent": Decimal("2700")}, {"Base rent": Decimal("2600")})
    assert r.monthly_overpayment == Decimal("0.00")
    assert compare_service_charges("x", Decimal("10"), Decimal("9")).status == "undercharged"


@pytest.mark.parametrize(
    "end,months,expected",
    [
        (date(2030, 12, 31), 6, date(2030, 6, 30)),
        (date(2027, 2, 28), 3, date(2026, 11, 30)),  # month end
        (date(2028, 2, 28), 3, date(2027, 11, 28)),  # 2028 is a leap year: not a month end
        (date(2027, 6, 15), 3, date(2027, 3, 15)),
    ],
)
def test_notice_deadline(end, months, expected):
    assert calculate_notice_deadline(end, months) == expected


def test_langchain_tool_wrapper():
    assert monthly_rent_tool.invoke({"base_rent": "2.700,00 €", "service_charges": "350"}) == "3050.00"
