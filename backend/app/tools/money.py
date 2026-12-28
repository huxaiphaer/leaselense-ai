"""Deterministic parsing of amounts and dates in German and English notation."""

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")

_AMOUNT_RE = re.compile(
    r"(?:€|EUR)?\s*(\d{1,3}(?:[.,\s]\d{3})*(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s*(?:€|EUR|Euro)?",
    re.IGNORECASE,
)


def q(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def parse_amount(raw: str | int | float | Decimal | None) -> Decimal | None:
    """Parse '2.500,00 €', '€2,500.00', 'EUR 2500' or '2 500,00' into Decimal('2500.00')."""
    if raw is None:
        return None
    if isinstance(raw, Decimal):
        return q(raw)
    if isinstance(raw, int | float):
        return q(Decimal(str(raw)))
    text = raw.strip().replace("\u00a0", " ")
    m = re.search(r"\d[\d.,\s]*\d|\d", text)
    if not m:
        return None
    num = m.group(0).strip().replace(" ", "")
    last_dot, last_comma = num.rfind("."), num.rfind(",")
    if last_dot >= 0 and last_comma >= 0:
        decimal_sep = "." if last_dot > last_comma else ","
    elif last_comma >= 0:
        decimal_sep = "," if len(num) - last_comma - 1 in (1, 2) else None
    elif last_dot >= 0:
        decimal_sep = "." if len(num) - last_dot - 1 in (1, 2) else None
    else:
        decimal_sep = None
    if decimal_sep:
        thousands = "," if decimal_sep == "." else "."
        num = num.replace(thousands, "").replace(decimal_sep, ".")
    else:
        num = num.replace(".", "").replace(",", "")
    try:
        return q(Decimal(num))
    except InvalidOperation:
        return None


def amounts_in(text: str) -> list[Decimal]:
    """All money-looking numbers in a text (used to check that a value is in its quotation)."""
    found = []
    for m in re.finditer(r"\d{1,3}(?:(?:[.,]| (?=\d{3}\b))\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?", text):
        v = parse_amount(m.group(0))
        if v is not None:
            found.append(v)
    return found


_MONTHS = {
    "januar": 1,
    "january": 1,
    "jan": 1,
    "februar": 2,
    "february": 2,
    "feb": 2,
    "märz": 3,
    "maerz": 3,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "mai": 5,
    "may": 5,
    "juni": 6,
    "june": 6,
    "jun": 6,
    "juli": 7,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sep": 9,
    "sept": 9,
    "oktober": 10,
    "october": 10,
    "okt": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "dezember": 12,
    "december": 12,
    "dez": 12,
    "dec": 12,
}
_MONTH_NAMES = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DMY = re.compile(r"\b(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4})\b")
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_D_MONTH_Y = re.compile(rf"\b(\d{{1,2}})\.?\s+({_MONTH_NAMES})\.?\s+(\d{{4}})\b", re.IGNORECASE)
_MONTH_D_Y = re.compile(rf"\b({_MONTH_NAMES})\.?\s+(\d{{1,2}}),?\s+(\d{{4}})\b", re.IGNORECASE)
_MONTH_Y = re.compile(rf"\b({_MONTH_NAMES})\.?\s+(\d{{4}})\b", re.IGNORECASE)
_SLASH = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")


def _safe(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def dates_in(text: str) -> list[date]:
    out: list[date] = []
    for m in _DMY.finditer(text):
        out.append(_safe(int(m[3]), int(m[2]), int(m[1])))
    for m in _ISO.finditer(text):
        out.append(_safe(int(m[1]), int(m[2]), int(m[3])))
    for m in _D_MONTH_Y.finditer(text):
        out.append(_safe(int(m[3]), _MONTHS[m[2].lower()], int(m[1])))
    for m in _MONTH_D_Y.finditer(text):
        out.append(_safe(int(m[3]), _MONTHS[m[1].lower()], int(m[2])))
    for m in _SLASH.finditer(text):
        out.append(_safe(int(m[3]), int(m[1]), int(m[2])))  # US style in English docs
    return [d for d in out if d]


def parse_date(raw: str | date | None) -> date | None:
    if raw is None:
        return None
    if isinstance(raw, date):
        return raw
    found = dates_in(raw)
    if found:
        return found[0]
    m = _MONTH_Y.search(raw)
    if m:
        return date(int(m[2]), _MONTHS[m[1].lower()], 1)
    return None


def month_in(text: str) -> date | None:
    """First 'Februar 2027' / '02/2027' style month reference, as the 1st of that month."""
    m = _MONTH_Y.search(text)
    if m:
        return date(int(m[2]), _MONTHS[m[1].lower()], 1)
    m = re.search(r"\b(\d{1,2})[./](\d{4})\b", text)
    if m and 1 <= int(m[1]) <= 12:
        return date(int(m[2]), int(m[1]), 1)
    return None
