"""Extraction + evidence verification (no database)."""

from datetime import date
from decimal import Decimal

import pytest

from app.agents.classify import classify_rules
from app.agents.extraction import Candidate, extract_rules, quote_on_page, verify_field
from app.agents.fields import FIELDS_BY_TYPE
from app.services.pdf import extract_pdf

SPEC = {s.name: s for s in FIELDS_BY_TYPE["lease_agreement"]}


@pytest.fixture
def pages(case_files):
    def load(case: str, index: int = 0):
        path = case_files(case)[index]
        pdf = extract_pdf(path.read_bytes())
        return [(p.page_number, p.text) for p in pdf.pages], pdf

    return load


def test_pdf_pages_language_and_ligatures(pages):
    pg, pdf = pages("berlin_coffee", 0)
    assert len(pg) == 3 and pdf.language == "de" and not pdf.ocr_required
    assert "Berlin Coffee GmbH" in pg[0][1]  # ligature 'ﬀ' normalised


def test_scanned_pdf_is_flagged(pages):
    _, pdf = pages("scanned_lease", 0)
    assert pdf.ocr_required and pdf.empty


@pytest.mark.parametrize(
    "case,index,expected",
    [
        ("berlin_coffee", 0, "lease_agreement"),
        ("berlin_coffee", 1, "amendment"),
        ("berlin_coffee", 2, "invoice"),
        ("harbor_books_en", 0, "lease_agreement"),
        ("harbor_books_en", 1, "invoice"),
    ],
)
def test_classification(pages, case, index, expected):
    pg, _ = pages(case, index)
    assert classify_rules(pg).doc_type == expected


def test_rules_extract_demo_lease_with_pages(pages):
    pg, _ = pages("berlin_coffee", 0)
    cands = extract_rules("lease_agreement", pg)
    pm = dict(pg)
    got = {n: verify_field(SPEC[n], cands[n], pm) for n in SPEC}
    assert got["monthly_base_rent"].value == Decimal("2500.00") and got["monthly_base_rent"].page == 2
    assert got["monthly_service_charges"].value == Decimal("350.00")
    assert got["rental_area_sqm"].value == Decimal("120.00")
    assert got["start_date"].value == date(2026, 1, 1)
    assert got["end_date"].value == date(2030, 12, 31)
    assert got["termination_notice_months"].value == 6
    assert got["tenant_name"].value == "Berlin Coffee GmbH"
    assert got["landlord_name"].value == "Spree Immobilien Verwaltung GmbH"
    assert all(v.status == "verified" for v in got.values())


def test_missing_information_is_null_not_invented(pages):
    pg, _ = pages("missing_fields", 0)
    cands = extract_rules("lease_agreement", pg)
    pm = dict(pg)
    assert (
        verify_field(SPEC["termination_notice_months"], cands["termination_notice_months"], pm).value is None
    )
    assert verify_field(SPEC["security_deposit"], cands["security_deposit"], pm).status == "not_found"


def test_hallucinated_quote_is_rejected(pages):
    pg, _ = pages("berlin_coffee", 0)
    fake = Candidate("1.900,00 €", 2, "Die monatliche Grundmiete beträgt 1.900,00 €.")
    v = verify_field(SPEC["monthly_base_rent"], fake, dict(pg))
    assert v.value is None and v.status == "unsupported" and "not found" in v.reason


def test_value_must_be_supported_by_its_quote(pages):
    pg, _ = pages("berlin_coffee", 0)
    real_quote = "(1) Die monatliche Grundmiete (netto kalt) beträgt 2.500,00 €"
    v = verify_field(SPEC["monthly_base_rent"], Candidate("2.600,00 €", 2, real_quote), dict(pg))
    assert v.value is None and v.reason == "value is not supported by the quotation"


def test_wrong_page_citation_is_corrected(pages):
    pg, _ = pages("berlin_coffee", 0)
    quote = "(1) Die monatliche Grundmiete (netto kalt) beträgt 2.500,00 €"
    v = verify_field(SPEC["monthly_base_rent"], Candidate("2500", 1, quote), dict(pg))
    assert v.status == "verified" and v.page == 2


def test_missing_quote_is_unsupported(pages):
    pg, _ = pages("berlin_coffee", 0)
    v = verify_field(SPEC["monthly_base_rent"], Candidate("2500", 2, None), dict(pg))
    assert v.status == "unsupported"


def test_quote_matching_tolerates_whitespace():
    assert quote_on_page("Die  Miete\nbeträgt 2.500,00 €", "xx die miete beträgt 2.500,00 € yy")
    assert not quote_on_page("Die Miete beträgt 9.999,00 €", "Die Miete beträgt 2.500,00 €")


# --- regressions from the independent review ---------------------------------------------

PAGE = "§ 3 Miete\n(1) Die monatliche Grundmiete beträgt 4.500,00 € netto.\nDas Mietverhältnis endet am 31.12.2030."


def test_one_digit_altered_quote_cannot_verify_a_wrong_value():
    fake = Candidate("4.800,00 €", 1, "(1) Die monatliche Grundmiete beträgt 4.800,00 € netto.")
    v = verify_field(SPEC["monthly_base_rent"], fake, {1: PAGE})
    assert v.value is None and v.status == "unsupported"


def test_altered_date_cannot_verify():
    v = verify_field(
        SPEC["end_date"], Candidate("31.12.2031", 1, "Das Mietverhältnis endet am 31.12.2031."), {1: PAGE}
    )
    assert v.value is None


def test_tiny_quote_is_rejected():
    v = verify_field(SPEC["termination_notice_months"], Candidate("3", 1, "3"), {1: PAGE})
    assert v.value is None


def test_stored_evidence_is_the_page_text():
    v = verify_field(
        SPEC["monthly_base_rent"],
        Candidate("4500", 1, "die monatliche  grundmiete beträgt 4.500,00 €"),
        {1: PAGE},
    )
    assert v.status == "verified" and v.quote == "Die monatliche Grundmiete beträgt 4.500,00 €"


def test_months_must_be_next_to_the_month_word():
    page = "Die Kündigungsfrist beträgt sechs Monate zum Ende eines Kalendermonats."
    spec = SPEC["termination_notice_months"]
    assert verify_field(spec, Candidate("1", 1, page), {1: page}).value is None
    assert verify_field(spec, Candidate("6", 1, page), {1: page}).value == 6
