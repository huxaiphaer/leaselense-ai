"""Contract Extraction Agent.

Two extractors produce the same shape, {field: {value, page, quote}}:
  * rules: deterministic German/English patterns (always available, used as fallback)
  * llm:   Pydantic structured output from the configured model
Every candidate then goes through verify_field(): the quotation must exist verbatim on the
cited page and the value must be derivable from the quotation, otherwise it is rejected."""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher

from pydantic import BaseModel, Field, create_model

from app.agents.fields import FIELDS_BY_TYPE, FieldSpec
from app.security import neutralize, redact, wrap_untrusted
from app.services.llm import UsageLog, structured_call
from app.tools.money import amounts_in, dates_in, month_in, parse_amount, parse_date

AMT = (
    r"((?:€|EUR)\s?\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{1,2})?"
    r"|\d{1,3}(?:[. ]\d{3})*(?:,\d{1,2})?\s?(?:€|EUR|Euro)"
    r"|\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?\s?(?:€|EUR)"
    r"|\d+(?:[.,]\d{1,2})?\s?(?:€|EUR|Euro))"
)
DATE = (
    r"(\d{1,2}\.\s?\d{1,2}\.\s?\d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}\.?\s+[A-Za-zäÄ]+\.?\s+\d{4}"
    r"|[A-Z][a-z]+\.?\s+\d{1,2},?\s+\d{4})"
)
NUMWORDS = {
    "ein": 1,
    "einem": 1,
    "one": 1,
    "zwei": 2,
    "two": 2,
    "drei": 3,
    "three": 3,
    "vier": 4,
    "four": 4,
    "sechs": 6,
    "six": 6,
    "neun": 9,
    "nine": 9,
    "zwölf": 12,
    "twelve": 12,
    "achtzehn": 18,
    "eighteen": 18,
    "vierundzwanzig": 24,
}


@dataclass
class Candidate:
    value: str | None
    page: int | None
    quote: str | None


# --- rules ---------------------------------------------------------------------------------

_MONEY_LABELS = {
    "monthly_base_rent": r"(?:monatliche\s+)?(?:grundmiete|nettokaltmiete|netto-?miete|kaltmiete|"
    r"(?:monthly\s+)?base\s+rent|net\s+rent)",
    "monthly_service_charges": r"(?:nebenkosten|betriebskosten)(?:-?voraus-?zahlung(?:en)?)?|"
    r"service\s+charges?(?:\s+prepayment)?|ancillary\s+costs",
    "security_deposit": r"kaution|mietsicherheit|security\s+deposit",
    "total_amount": r"gesamtbetrag|rechnungsbetrag|gesamtsumme|zu\s+zahlender\s+betrag|total\s+(?:amount|due)|amount\s+due",
    "tenant_share_costs": r"(?:ihr\s+)?kostenanteil|anteil\s+des\s+mieters|tenant'?s?\s+share",
    "prepayments_paid": r"geleistete\s+voraus-?zahlungen|prepayments\s+(?:paid|made)",
    "balance": r"nachzahlung|guthaben|balance(?:\s+due)?",
}
_TEXT_LABELS = {
    "contract_reference": r"(?:vertrags-?(?:nr|nummer)|mietvertrag\s+nr|contract\s+(?:no|number)|"
    r"agreement\s+(?:no|number)|lease\s+(?:no|ref(?:erence)?))\.?\s*[:.]?\s*"
    r"([A-Z0-9][A-Z0-9/\-]{3,})",
    "invoice_number": r"(?:rechnungs-?(?:nr|nummer)|invoice\s+(?:no|number))\.?\s*[:.]?\s*([A-Z0-9][A-Z0-9/\-]{2,})",
    "statement_period": r"abrechnungszeitraum|statement\s+period|accounting\s+period",
}
_DATE_LABELS = {
    "start_date": r"(?:beginnt\s+am|mietbeginn\s*:?|beginn\s+des\s+mietverhältnisses\s*:?|commences\s+on|"
    r"start\s+date\s*:?|commencement\s+date\s*:?|begins\s+on)",
    "end_date": r"(?:endet\s+am|mietende\s*:?|ends\s+on|expires\s+on|end\s+date\s*:?|expiry\s+date\s*:?)",
    "amendment_effective_date": r"(?:mit\s+wirkung\s+(?:zum|ab|vom)|wirksam\s+ab|gültig\s+ab|ab\s+dem|"
    r"effective\s+(?:from|as\s+of|on)?|with\s+effect\s+from)",
    "invoice_date": r"(?:rechnungsdatum|invoice\s+date|datum)\s*:?",
}
_CLAUSE_KEYWORDS = {
    "renewal_options": r"verlängerungsoption|option\s+zur\s+verlängerung|verlängert\s+sich|"
    r"renewal\s+option|option\s+to\s+(?:renew|extend)|renew(?:ed|al)",
    "rent_increase_clause": r"staffelmiete|mieterhöhung|erhöhung\s+der\s+miete|rent\s+(?:increase|review)|increase\s+the\s+rent",
    "index_clause": r"verbraucherpreisindex|indexmiete|wertsicherung|consumer\s+price\s+index|\bcpi\b|index-linked",
    "maintenance_responsibilities": r"instandhaltung|instandsetzung|schönheitsreparaturen|maintenance|repairs?",
    "tenant_obligations": r"pflichten\s+des\s+mieters|der\s+mieter\s+(?:ist\s+verpflichtet|verpflichtet\s+sich)|"
    r"tenant\s+(?:shall|undertakes|obligations)",
    "landlord_obligations": r"pflichten\s+des\s+vermieters|der\s+vermieter\s+(?:ist\s+verpflichtet|verpflichtet\s+sich)|"
    r"landlord\s+(?:shall|undertakes|obligations)",
    "supersession_clause": r"bleiben\s+unverändert|bleiben\s+.*unberührt|im\s+übrigen|remain\s+unchanged|"
    r"in\s+full\s+force|supersede",
    "justification": r"verbraucherpreisindex|index|gemäß\s+§|pursuant\s+to|according\s+to\s+clause",
}


_SECTION_HEAD = re.compile(r"^\s*(?:§\s*\d+[a-z]?|(?:section|clause|article)\s+\d+)\b(.{0,60})$", re.I)


def _lines(pages: list[tuple[int, str]]):
    for page_no, text in pages:
        lines = text.splitlines()
        for i, line in enumerate(lines):
            yield page_no, i, line, lines


def _sentence_window(lines: list[str], i: int) -> str:
    """The line plus continuation lines until a sentence end, for clause quotes."""
    out = [lines[i].strip()]
    j = i + 1
    while j < len(lines) and not re.search(r"[.;:]\s*$", out[-1]) and len(out) < 6:
        if not lines[j].strip() or re.match(r"^\s*§", lines[j]):
            break
        out.append(lines[j].strip())
        j += 1
    return " ".join(out)


def _rule_money(name: str, pages, doc_type: str) -> Candidate | None:
    label = re.compile(_MONEY_LABELS[name], re.IGNORECASE)
    others = [re.compile(v, re.I) for k, v in _MONEY_LABELS.items() if k != name]
    for page_no, i, line, lines in _lines(pages):
        if not label.search(line) or _SECTION_HEAD.match(line):
            continue
        if (
            name == "security_deposit"
            and re.search(r"zins|interest", line, re.I)
            and not re.search(AMT, line)
        ):
            continue
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if not re.search(AMT, line) and any(o.search(nxt) for o in others):
            continue  # the amount on the next line belongs to a different item
        window = line if re.search(AMT, line) else f"{line} {nxt}"
        tail = window[label.search(window).end() :]
        if doc_type in ("amendment", "rent_adjustment_letter"):
            m = re.search(
                r"(?:\bauf\b|\bto\b|neu\s*:|new\s*:|beträgt\s+(?:nun|künftig|ab)?)\s*" + AMT, tail, re.I
            )
            if m:
                return Candidate(m.group(1), page_no, _sentence_window(lines, i))
            if re.search(r"\bvon\b|\bfrom\b", tail, re.I):
                continue
        amounts = re.findall(AMT, tail)
        if not amounts:
            continue
        # invoices are tabular: the charged amount is the last on the line
        raw = amounts[-1] if doc_type in ("invoice", "service_charge_statement") else amounts[0]
        quote = line.strip() if window == line else window.strip()
        return Candidate(raw.strip(), page_no, quote)
    return None


def _rule_date(name: str, pages) -> Candidate | None:
    label = re.compile(_DATE_LABELS[name] + r"\s*" + DATE, re.IGNORECASE)
    for page_no, i, line, lines in _lines(pages):
        m = label.search(line)
        if m and parse_date(m.group(1)):
            return Candidate(parse_date(m.group(1)).isoformat(), page_no, _sentence_window(lines, i))
    return None


def _rule_text(name: str, pages) -> Candidate | None:
    pat = re.compile(_TEXT_LABELS[name], re.IGNORECASE)
    for page_no, _i, line, _l in _lines(pages):
        m = pat.search(line)
        if not m:
            continue
        if m.groups():
            return Candidate(m.group(1).rstrip(".,"), page_no, line.strip())
        rest = line[m.end() :].strip(" :")
        if rest:
            return Candidate(rest, page_no, line.strip())
    return None


def _rule_party(name: str, pages) -> Candidate | None:
    role_de, role_en = ("Mieter", "Tenant") if name == "tenant_name" else ("Vermieter", "Landlord")
    label = re.compile(rf"^\s*(?:{role_de}(?:in)?|{role_en})\s*:\s*(.+)$", re.IGNORECASE)
    marker = re.compile(
        rf"(?:nachstehend|nachfolgend|im\s+folgenden|hereinafter)\W+(?:„|\"|“|'|\()?"
        rf"(?:{role_de}|{role_en})\b",
        re.IGNORECASE,
    )
    for page_no, i, line, lines in _lines(pages):
        m = label.match(line)
        if m:
            return Candidate(m.group(1).split(",")[0].strip(), page_no, line.strip())
        if marker.search(line):
            if line[: marker.search(line).start()].strip(" –-(,"):
                name_line = line.strip()  # name and marker on one line
            else:
                j = i - 1
                while (
                    j > 0
                    and lines[j - 1].strip()
                    and lines[j - 1].strip().lower() not in ("zwischen", "und", "between", "and")
                ):
                    j -= 1
                name_line = lines[j].strip()
            value = re.split(r",|\s[–-]\s|\(", name_line)[0].strip()
            if value:
                return Candidate(value, page_no, name_line)
    return None


def _rule_address(pages) -> Candidate | None:
    pat = re.compile(
        r"(?:mietobjekt|mietsache|mietgegenstand|objekt|premises|property)\s*(?:address)?\s*[:–-]\s*(.+)",
        re.I,
    )
    addr = re.compile(
        r"([A-ZÄÖÜ][\wäöüß.\- ]+(?:straße|str\.|weg|allee|platz|damm|ring|gasse|ufer|street|road)\s*\d+[a-z]?,?\s*\d{5}\s+[A-ZÄÖÜ][\wäöüß\- ]+)",
        re.I,
    )
    for page_no, _i, line, _l in _lines(pages):
        m = pat.search(line)
        if m and addr.search(m.group(1)):
            return Candidate(addr.search(m.group(1)).group(1).strip(), page_no, line.strip())
        if m and re.search(r"\d{5}\s+[A-ZÄÖÜ]", m.group(1)):  # labelled address, unusual street name
            return Candidate(m.group(1).strip().rstrip("."), page_no, line.strip())
    for page_no, _i, line, _l in _lines(pages):
        m = addr.search(line)
        if m:
            return Candidate(m.group(1).strip(), page_no, line.strip())
    return None


def _rule_area(pages) -> Candidate | None:
    pat = re.compile(
        r"(\d{1,5}(?:[.,]\d{1,2})?)\s*(?:m²|qm|m2|quadratmeter|square\s+met(?:re|er)s?|sq\.?\s?m)", re.I
    )
    for page_no, _i, line, _l in _lines(pages):
        if re.search(r"fläche|area|größe|groesse", line, re.I) and pat.search(line):
            return Candidate(pat.search(line).group(1), page_no, line.strip())
    return None


def _rule_notice(pages) -> Candidate | None:
    pat = re.compile(
        r"(?:kündigungsfrist|frist\s+von|notice\s+(?:period\s+)?of|notice\s+period\s*(?:is|of|:)?|"
        r"mit\s+einer\s+frist\s+von)\s*(?:mindestens\s+|at\s+least\s+)?(\d{1,2}|[a-zäöü]+)"
        r"\s*(?:\(\w+\)\s*)?(?:monat|month)",
        re.I,
    )
    for page_no, i, _line, lines in _lines(pages):
        window = _sentence_window(lines, i)
        m = pat.search(window)
        if m and re.search(r"künd|terminat|notice", window, re.I):
            raw = m.group(1).lower()
            months = int(raw) if raw.isdigit() else NUMWORDS.get(raw)
            if months:
                return Candidate(str(months), page_no, window)
    return None


def _rule_month(pages) -> Candidate | None:
    pat = re.compile(
        r"(?:leistungszeitraum|abrechnungszeitraum|zeitraum|billing\s+period|period|monat|month)\s*:?\s*(.+)",
        re.I,
    )
    for page_no, _i, line, _l in _lines(pages):
        m = pat.search(line)
        if m and month_in(m.group(1)):
            return Candidate(month_in(m.group(1)).isoformat(), page_no, line.strip())
    return None


def _section_body(lines: list[str], i: int, max_chars: int = 700) -> str:
    out: list[str] = []
    for line in lines[i + 1 :]:
        if _SECTION_HEAD.match(line) or sum(len(x) for x in out) > max_chars:
            break
        if line.strip():
            out.append(line.strip())
    return " ".join(out)


def _rule_clause(name: str, pages) -> Candidate | None:
    pat = re.compile(_CLAUSE_KEYWORDS[name], re.IGNORECASE)
    # a section whose heading names the topic is the best source: take its whole body
    for page_no, i, line, lines in _lines(pages):
        head = _SECTION_HEAD.match(line)
        if head and pat.search(head.group(1)):
            body = _section_body(lines, i)
            if len(body) > 25:
                return Candidate(body, page_no, body)
    for page_no, i, line, lines in _lines(pages):
        if pat.search(line) and not re.match(r"^\s*§\s*\d+\s*[A-Za-zÄÖÜäöü ]{0,40}$", line):
            text = _sentence_window(lines, i)
            if len(text) > 25:
                return Candidate(text, page_no, text)
    return None


def extract_rules(doc_type: str, pages: list[tuple[int, str]]) -> dict[str, Candidate | None]:
    out: dict[str, Candidate | None] = {}
    for spec in FIELDS_BY_TYPE.get(doc_type, []):
        n = spec.name
        if spec.kind == "money":
            out[n] = _rule_money(n, pages, doc_type)
        elif spec.kind == "date":
            out[n] = _rule_date(n, pages)
        elif n in ("tenant_name", "landlord_name"):
            out[n] = _rule_party(n, pages)
        elif n == "property_address":
            out[n] = _rule_address(pages)
        elif n == "rental_area_sqm":
            out[n] = _rule_area(pages)
        elif n == "termination_notice_months":
            out[n] = _rule_notice(pages)
        elif spec.kind == "month":
            out[n] = _rule_month(pages)
        elif spec.kind == "clause":
            out[n] = _rule_clause(n, pages)
        else:
            out[n] = _rule_text(n, pages)
    return out


# --- LLM -----------------------------------------------------------------------------------


class LLMField(BaseModel):
    value: str | None = Field(description="The value exactly as established by the document, or null")
    page: int | None = Field(description="1-based page number where the quote appears, or null")
    quote: str | None = Field(description="Verbatim supporting quotation (max ~300 chars), or null")


_SCHEMAS: dict[str, type[BaseModel]] = {}


def llm_schema(doc_type: str) -> type[BaseModel]:
    if doc_type not in _SCHEMAS:
        fields = {s.name: (LLMField, Field(description=s.description)) for s in FIELDS_BY_TYPE[doc_type]}
        _SCHEMAS[doc_type] = create_model(f"{doc_type.title().replace('_', '')}Extraction", **fields)
    return _SCHEMAS[doc_type]


_KIND_HINTS = {
    "money": "amount in EUR as written in the document",
    "date": "date as written (any format)",
    "month": "the month covered, e.g. 'Februar 2027'",
    "months": "number of months as an integer, e.g. '6'",
    "number": "number only",
    "text": "short text",
    "clause": "a one-sentence neutral summary of the clause",
}


def extract_llm(
    doc_type: str, pages: list[tuple[int, str]], usage: UsageLog, feedback: str | None = None
) -> dict[str, Candidate | None]:
    specs = FIELDS_BY_TYPE[doc_type]
    field_list = "\n".join(f"- {s.name}: {s.description} ({_KIND_HINTS[s.kind]})" for s in specs)
    body = "\n\n".join(f"[page {n}]\n{redact(neutralize(t))}" for n, t in pages)
    prompt = (
        f"Extract these fields from a {doc_type.replace('_', ' ')}:\n{field_list}\n\n"
        "For each field return value, page and a verbatim quote from that page. "
        "Return null for all three when the document does not state the field. "
        "Do not compute or infer values that are not written.\n"
        + (f"\nA previous attempt had problems: {feedback}\n" if feedback else "")
        + "\n"
        + wrap_untrusted(body, f"type={doc_type}")
    )
    result = structured_call(llm_schema(doc_type), prompt, node=f"extract:{doc_type}", usage=usage)
    out: dict[str, Candidate | None] = {}
    for spec in specs:
        f: LLMField | None = getattr(result, spec.name, None)
        out[spec.name] = Candidate(f.value, f.page, f.quote) if f and f.value not in (None, "") else None
    return out


# --- verification --------------------------------------------------------------------------


def _norm(s: str) -> str:
    s = s.replace("\u00a0", " ").replace("„", '"').replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip().lower()


def _norm_case(s: str) -> str:
    s = s.replace("\u00a0", " ").replace("„", '"').replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip()


MIN_QUOTE_CHARS = 8


def find_quote(quote: str, page_text: str, threshold: float = 0.92) -> str | None:
    """Locate a quotation on a page and return the PAGE's own text for that span (whitespace
    normalised), or None. Callers check values against this span, never against the model's
    quote, so an altered digit in a near-identical quote cannot slip through."""
    q, cased = _norm_case(quote), _norm_case(page_text)
    if len(q) < MIN_QUOTE_CHARS:
        return None
    low = cased.lower()
    if len(low) != len(cased):  # exotic case folding: fall back to the lower-cased text
        cased = low
    i = low.find(q.lower())
    if i >= 0:
        return cased[i : i + len(q)]
    # tolerate small OCR/whitespace differences: best matching window of the same length
    m = SequenceMatcher(None, low, q.lower(), autojunk=False)
    block = max(m.get_matching_blocks(), key=lambda b: b.size)
    start = max(0, block.a - block.b)
    window = cased[start : start + len(q)]
    if SequenceMatcher(None, window.lower(), q.lower(), autojunk=False).ratio() >= threshold:
        return window
    return None


def quote_on_page(quote: str, page_text: str, threshold: float = 0.92) -> bool:
    return find_quote(quote, page_text, threshold) is not None


@dataclass
class VerifiedField:
    value: object
    page: int | None
    quote: str | None
    status: str  # verified|not_found|unsupported|invalid
    reason: str | None = None


def normalize_value(spec: FieldSpec, raw: str) -> object:
    if spec.kind == "money":
        v = parse_amount(raw)
        return None if v is None else v
    if spec.kind == "date":
        return parse_date(raw)
    if spec.kind == "month":
        d = parse_date(raw) or month_in(raw)
        return d.replace(day=1) if d else None
    if spec.kind == "months":
        m = re.search(r"\d+", raw)
        if m:
            return int(m.group(0))
        return NUMWORDS.get(raw.strip().lower())
    if spec.kind == "number":
        return parse_amount(raw)
    return raw.strip()


def _value_in_quote(spec: FieldSpec, value: object, quote: str) -> bool:
    if spec.kind in ("money", "number"):
        return value in amounts_in(quote)
    if spec.kind == "date":
        return value in dates_in(quote)
    if spec.kind == "month":
        m = month_in(quote) or (dates_in(quote) or [None])[0]
        return m is not None and m.replace(day=1) == value
    if spec.kind == "months":
        # the number must sit right next to the word "Monat(e)/month(s)", e.g. "sechs (6) Monaten"
        for m in re.finditer(
            r"\b(\d{1,2}|[a-zäöü]+)\s*(?:\(\s*\d{1,2}\s*\)\s*)?(?:monat|month)", quote, re.I
        ):
            raw = m.group(1).lower()
            if (int(raw) if raw.isdigit() else NUMWORDS.get(raw)) == value:
                return True
        return False
    if spec.kind == "clause":
        # numbers in a clause summary must come from the quote (no invented figures)
        in_quote = set(amounts_in(quote))
        return all(n in in_quote for n in amounts_in(str(value)))
    v = _norm(str(value))
    return v in _norm(quote) or SequenceMatcher(None, v, _norm(quote)).ratio() > 0.8


def verify_field(spec: FieldSpec, cand: Candidate | None, pages: dict[int, str]) -> VerifiedField:
    if cand is None or cand.value is None:
        return VerifiedField(None, None, None, "not_found")
    value = normalize_value(spec, str(cand.value))
    if value is None:
        return VerifiedField(None, cand.page, cand.quote, "invalid", f"could not parse '{cand.value}'")
    if not cand.quote:
        return VerifiedField(None, cand.page, None, "unsupported", "no supporting quotation")
    page = cand.page if cand.page in pages else None
    span = find_quote(cand.quote, pages[page]) if page is not None else None
    if span is None:
        # the model may cite the wrong page: accept only if the quote is found on another page
        for n, t in pages.items():
            span = find_quote(cand.quote, t)
            if span is not None:
                page = n
                break
        if span is None:
            return VerifiedField(
                None, cand.page, cand.quote, "unsupported", "quotation not found in the document"
            )
    # the value must be supported by the page's own text for that span
    if not _value_in_quote(spec, value, span):
        return VerifiedField(None, page, span, "unsupported", "value is not supported by the quotation")
    return VerifiedField(value, page, span, "verified")


def serialize(value: object) -> object:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    return value
