"""Financial analysis, supersession, risk and verification logic on hand-built documents."""

from decimal import Decimal

from conftest import TODAY

from app.agents import analysis as A


def ev(v, page=1, quote=None, status="verified"):
    return {"value": v, "page": page, "quote": quote or f"value {v}", "validation_status": status}


def doc(id_, doc_type, fields, pages=None, created="2026-01-01"):
    pages = pages or {1: " ".join(f["quote"] for f in fields.values() if f.get("quote"))}
    return A.Doc(
        id=id_, filename=f"{id_}.pdf", doc_type=doc_type, fields=fields, pages=pages, created_at=created
    )


LEASE = doc(
    "lease",
    "lease_agreement",
    {
        "monthly_base_rent": ev("2500.00", quote="Grundmiete 2.500,00 €"),
        "monthly_service_charges": ev("350.00", quote="Nebenkosten 350,00 €"),
        "start_date": ev("2026-01-01", quote="beginnt am 01.01.2026"),
        "end_date": ev("2030-12-31", quote="endet am 31.12.2030"),
        "termination_notice_months": ev(6, quote="Frist von sechs Monaten"),
        "rental_area_sqm": ev("120.00", quote="120 m2"),
    },
)
AMEND = doc(
    "amend",
    "amendment",
    {
        "monthly_base_rent": ev("2700.00", quote="auf 2.700,00 €"),
        "amendment_effective_date": ev("2027-01-01", quote="mit Wirkung zum 01.01.2027"),
    },
)


def invoice(base, svc, period="2027-02-01", id_="inv"):
    return doc(
        id_,
        "invoice",
        {
            "monthly_base_rent": ev(base, quote=f"Grundmiete {base}"),
            "monthly_service_charges": ev(svc, quote=f"Nebenkosten {svc}"),
            "billing_period": ev(period, quote=f"Leistungszeitraum {period}"),
            "total_amount": ev(
                str(Decimal(base) + Decimal(svc)), quote=f"Gesamt {Decimal(base) + Decimal(svc)}"
            ),
            "invoice_number": ev(id_.upper(), quote=f"Nr {id_.upper()}"),
        },
    )


def test_amendment_supersedes_lease_from_effective_date():
    terms = A.build_terms(LEASE, [AMEND])
    from datetime import date

    assert A.term_at(terms, "monthly_base_rent", date(2026, 12, 31))["value"] == "2500.00"
    assert A.term_at(terms, "monthly_base_rent", date(2027, 1, 1))["value"] == "2700.00"
    assert A.term_at(terms, "monthly_service_charges", date(2027, 6, 1))["value"] == "350.00"


def test_financial_analysis_demo():
    terms = A.build_terms(LEASE, [AMEND])
    fin, findings = A.financial_analysis(terms, [invoice("2800.00", "350.00")], TODAY)
    cur = fin["current"]
    assert cur["monthly_base_rent"] == "2700.00" and cur["monthly_total"] == "3050.00"
    assert cur["rent_per_sqm"] == "22.50"
    assert fin["latest_invoice"]["charged_total"] == "3150.00"
    assert fin["potential_monthly_overpayment"] == "100.00" and fin["projected_annual_impact"] == "1200.00"
    over = [f for f in findings if f.kind == "overpayment"]
    assert len(over) == 1 and over[0].amount == Decimal("100.00")
    # evidence: amendment rent + effective date + invoice line
    assert {e["document_id"] for e in over[0].evidence} == {"amend", "inv"}


def test_invoice_before_amendment_uses_old_rent():
    terms = A.build_terms(LEASE, [AMEND])
    _, findings = A.financial_analysis(terms, [invoice("2500.00", "350.00", "2026-12-01")], TODAY)
    assert not [f for f in findings if f.kind == "overpayment"]


def test_without_amendment_the_2800_invoice_is_300_over():
    terms = A.build_terms(LEASE, [])
    fin, _ = A.financial_analysis(terms, [invoice("2800.00", "350.00")], TODAY)
    assert fin["potential_monthly_overpayment"] == "300.00"


def test_risks_notice_deadline():
    risks = A.detect_risks(LEASE, [AMEND], [], TODAY, A.build_terms(LEASE, [AMEND]))
    dl = next(r for r in risks if r.title == "Termination notice deadline")
    assert dl.due_date == "2030-06-30" and dl.basis == "calculation"


def test_verification_downgrades_unsupported_findings():
    bogus = A.FindingDraft(
        kind="risk",
        severity="high",
        basis="contractual_fact",
        title="Invented clause",
        description="Tenant must pay the landlord's taxes.",
        evidence=[{"document_id": "lease", "page": 1, "quote": "Mieter zahlt Grundsteuer"}],
    )
    out = A.verify([LEASE], [bogus], None)
    f = out[0]
    assert f.requires_review and f.basis == "ai_interpretation" and f.description.startswith("UNVERIFIED")


def test_conflicting_amendments_are_flagged():
    other = doc(
        "amend2",
        "amendment",
        {
            "monthly_base_rent": ev("2650.00", quote="auf 2.650,00 €"),
            "amendment_effective_date": ev("2027-01-01", quote="mit Wirkung zum 01.01.2027"),
        },
        created="2026-11-02",
    )
    out = A.verify([LEASE, AMEND, other], [], None)
    assert any(f.kind == "conflict" and f.requires_review for f in out)


def test_missing_critical_field_goes_to_review():
    lease = doc(
        "l2",
        "lease_agreement",
        {
            **LEASE.fields,
            "termination_notice_months": {
                "label": "Termination notice",
                "value": None,
                "validation_status": "not_found",
            },
        },
    )
    out = A.verify([lease], [], None)
    assert any(f.kind == "missing_evidence" and f.requires_review for f in out)


# --- regressions from the independent review ---------------------------------------------


def test_no_invoice_total_error_when_a_line_is_unverified():
    inv = invoice("2800.00", "350.00")
    inv.fields["monthly_service_charges"] = {"value": None, "validation_status": "unsupported"}
    inv.fields["total_amount"] = ev("3150.00", quote="Gesamt 3150.00")
    _, findings = A.financial_analysis(A.build_terms(LEASE, [AMEND]), [inv], TODAY)
    assert not [f for f in findings if f.kind == "invoice_error"]


def test_amended_end_date_cites_the_amendment():
    ext = doc(
        "ext",
        "amendment",
        {
            "end_date": ev("2035-12-31", quote="endet am 31.12.2035"),
            "amendment_effective_date": ev("2027-01-01", quote="mit Wirkung zum 01.01.2027"),
        },
    )
    from datetime import date

    terms = A.build_terms(LEASE, [ext])
    risks = A.detect_risks(LEASE, [ext], [], date(2027, 3, 1), terms)
    dl = next(r for r in risks if r.title == "Termination notice deadline")
    assert dl.due_date == "2035-06-30"
    assert {e["document_id"] for e in dl.evidence if e.get("field") == "end_date"} == {"ext"}


def test_unverified_second_lease_is_not_a_conflict():
    other = doc(
        "lease2", "lease_agreement", {"monthly_base_rent": {"value": None, "validation_status": "not_found"}}
    )
    out = A.verify([LEASE, other], [], None)
    assert not any(f.title.startswith("Two rental agreements") for f in out)


def test_superseded_entries_carry_their_term():
    ext = doc(
        "ext",
        "amendment",
        {
            "end_date": ev("2035-12-31", quote="endet am 31.12.2035"),
            "monthly_base_rent": ev("2700.00", quote="auf 2.700,00 €"),
            "amendment_effective_date": ev("2027-01-01", quote="mit Wirkung zum 01.01.2027"),
        },
    )
    fin, _ = A.financial_analysis(A.build_terms(LEASE, [ext]), [invoice("2700.00", "350.00")], TODAY)
    assert {e["term"] for e in fin["current"]["superseded"]} == {"monthly_base_rent", "end_date"}
