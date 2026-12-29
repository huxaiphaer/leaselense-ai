"""The controllers on their own: queries, tenant isolation and calculations, without HTTP."""

import uuid
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.controllers import accounts, contracts, dashboard, demo, documents
from app.controllers.errors import Gone, InvalidCredentials, InvalidInput, NotFound, NotSignedIn

# --- pure calculations (no database) -------------------------------------------------------------


def contract(**financial):
    return SimpleNamespace(title="Shop", financial=financial)


def finding(kind="risk", severity="medium", status="open", due_date=None):
    return SimpleNamespace(
        id=uuid.uuid4(), contract_id=uuid.uuid4(), kind=kind, severity=severity, status=status,
        due_date=due_date, title=f"{kind} {due_date or ''}".strip(),
    )  # fmt: skip


def test_portfolio_totals_are_decimal_and_annualised():
    t = dashboard.portfolio_totals(
        [
            contract(current={"monthly_total": "3,150.00", "monthly_base_rent": "2,700", "rental_area_sqm": "100"},
                     potential_monthly_overpayment="100.00"),
            contract(current={"monthly_total": "1000", "monthly_base_rent": "800", "rental_area_sqm": "50"}),
        ]
    )  # fmt: skip
    assert t.monthly_rent == Decimal("4150.00")
    assert t.annual_rent == Decimal("49800.00")
    assert t.monthly_overpayment == Decimal("100.00")
    assert t.annual_overpayment == Decimal("1200.00")
    assert t.rent_per_sqm == Decimal("23.33")  # 3500 / 150


def test_portfolio_totals_without_area_or_figures():
    t = dashboard.portfolio_totals([contract(), SimpleNamespace(financial=None)])
    assert t.monthly_rent == Decimal("0.00") and t.rent_per_sqm is None


def test_upcoming_deadlines_skip_past_sort_and_limit():
    today = date(2026, 12, 28)
    found = [finding("deadline", due_date=f"2027-01-{d:02d}") for d in (9, 2, 5, 1, 3, 4, 7, 8)]
    found += [finding("deadline", due_date="2026-12-01"), finding("risk", due_date="2027-01-01")]
    dates = [d["due_date"] for d in dashboard.upcoming_deadlines(found, today)]
    assert dates == ["2027-01-01", "2027-01-02", "2027-01-03", "2027-01-04", "2027-01-05", "2027-01-07"]


def test_summarize_counts_risks_reviews_and_usage():
    found = [
        finding("risk", "high"),
        finding("conflict", "medium", status="pending_review"),
        finding("overpayment", "high"),  # money, not a risk
        finding("deadline", "low", due_date="2027-03-01"),
    ]
    inv = {"billing_period": "2026-11-01", "invoice_number": "R-1", "expected_total": "3050",
           "charged_total": "3150", "monthly_overpayment": "100"}  # fmt: skip
    out = dashboard.summarize(
        contracts=[contract(current={"monthly_total": "3150"}, invoices=[inv])],
        findings=found,
        documents_by_status={"analyzed": 3},
        llm_totals=(2, 100, 50, Decimal("0.00123456789"), 812.4),
        average_run_ms=None,
        today=date(2026, 12, 28),
    )
    assert out["contracts_under_management"] == 1
    assert out["total_monthly_rent"] == "3150.00"
    assert out["flagged_risks"] == 2 and out["pending_reviews"] == 1
    assert out["risk_breakdown"] == {"high": 1, "medium": 1, "low": 1}
    assert out["discrepancy_chart"] == [
        {"contract": "Shop", "period": "2026-11", "invoice": "R-1", "expected": "3050", "charged": "3150",
         "overpayment": "100"}
    ]  # fmt: skip
    assert out["ai_usage"] == {
        "llm_calls": 2, "prompt_tokens": 100, "completion_tokens": 50, "cost_usd": "0.001235",
        "avg_llm_latency_ms": 812, "avg_analysis_ms": 0,
    }  # fmt: skip


def test_risks_sorted_high_first_then_by_due_date():
    found = [finding(severity="low"), finding(severity="high", due_date="2027-05-01"),
             finding(severity="unknown"), finding(severity="high", due_date="2027-02-01"), finding(severity="medium")]  # fmt: skip
    ordered = [(f.severity, f.due_date) for f in contracts.risks_by_urgency(found)]
    assert ordered == [
        ("high", "2027-02-01"),
        ("high", "2027-05-01"),
        ("medium", None),
        ("low", None),
        ("unknown", None),
    ]


def test_report_and_missing_file():
    c = SimpleNamespace(id=uuid.uuid4(), title="Lease", report={"summary": "ok"})
    assert contracts.report(c) == {"contract_id": str(c.id), "title": "Lease", "summary": "ok"}
    with pytest.raises(Gone):
        documents.stored_file(SimpleNamespace(storage_path="/nonexistent/x.pdf"))


def test_analyze_does_not_restart_a_running_analysis():
    scheduled = []
    doc = SimpleNamespace(id=uuid.uuid4(), status="processing", progress_message="…")
    r = documents.analyze(None, doc, sync=False, schedule=lambda *a: scheduled.append(a))
    assert r.message == "Analysis already running" and not scheduled


# --- against the database ------------------------------------------------------------------------


@pytest.fixture
def db(migrated):
    from app.db import SessionLocal

    with SessionLocal() as s:
        yield s


def new_tenant(db, name="T"):
    from app.models import Tenant

    t = Tenant(name=name, api_key_hash=uuid.uuid4().hex)
    db.add(t)
    db.commit()
    return t


@pytest.fixture
def two_tenants(db):
    """Tenant A with one contract, a document and three findings; tenant B with the same shape."""
    from app.models import Contract, Document, Finding

    def fill(t):
        c = Contract(
            tenant_id=t.id, title=f"{t.name} lease", financial={"current": {"monthly_total": "1000"}}
        )
        db.add(c)
        db.flush()
        d = Document(tenant_id=t.id, contract_id=c.id, filename="a.pdf", storage_path="/nonexistent/a.pdf",
                     sha256=uuid.uuid4().hex, size_bytes=1)  # fmt: skip
        db.add(d)
        for kind, status in (("risk", "open"), ("conflict", "rejected"), ("deadline", "open")):
            db.add(Finding(tenant_id=t.id, contract_id=c.id, fingerprint=uuid.uuid4().hex[:40], kind=kind,
                           severity="high", basis="contractual_fact", title=kind, description="", status=status))  # fmt: skip
        db.commit()
        return SimpleNamespace(tenant=t, contract=c, document=d)

    return fill(new_tenant(db, "A")), fill(new_tenant(db, "B"))


def test_lookups_never_cross_tenants(db, two_tenants):
    a, b = two_tenants
    assert documents.get_document(db, a.tenant.id, a.document.id).id == a.document.id
    assert contracts.get_contract(db, a.tenant.id, a.contract.id).id == a.contract.id
    for lookup, row_id in (
        (documents.get_document, b.document.id),
        (contracts.get_contract, b.contract.id),
        (contracts.get_finding, contracts.contract_findings(db, b.contract)[0].id),
        (documents.get_document, uuid.uuid4()),
    ):
        with pytest.raises(NotFound):
            lookup(db, a.tenant.id, row_id)


def test_lists_are_tenant_scoped(db, two_tenants):
    a, b = two_tenants
    assert [d.id for d in documents.list_documents(db, a.tenant.id)] == [a.document.id]
    assert documents.list_documents(db, a.tenant.id, b.contract.id) == []
    assert [c.id for c in contracts.list_contracts(db, b.tenant.id)] == [b.contract.id]


def test_counts_leave_out_rejected_and_non_risk_findings(db, two_tenants):
    a, _ = two_tenants
    assert contracts.contract_counts(db, a.contract) == (1, 1)
    [summary] = contracts.summaries(db, a.tenant.id)
    assert summary.open_risks == 1 and summary.document_count == 1 and summary.monthly_total == "1000"
    assert {f.kind for f in contracts.contract_findings(db, a.contract, ("risk", "deadline"))} == {
        "risk",
        "deadline",
    }


def test_dashboard_reads_only_its_tenant(db, two_tenants):
    a, _ = two_tenants
    out = dashboard.dashboard(db, a.tenant.id, date(2026, 12, 28))
    assert out["contracts_under_management"] == 1
    assert out["total_monthly_rent"] == "1000.00"
    assert out["flagged_risks"] == 1  # the rejected conflict is not counted
    assert out["documents_by_status"] == {"uploaded": 1}


def test_dashboard_of_an_empty_tenant(db):
    out = dashboard.dashboard(db, new_tenant(db).id, date(2026, 12, 28))
    assert out["contracts_under_management"] == 0 and out["upcoming_deadlines"] == []
    assert out["average_rent_per_sqm"] is None and out["ai_usage"]["llm_calls"] == 0


def test_reset_wipes_one_tenant_only(db, two_tenants):
    a, b = two_tenants
    assert demo.reset(db, a.tenant.id) == {"ok": True}
    assert contracts.list_contracts(db, a.tenant.id) == []
    assert documents.list_documents(db, a.tenant.id) == []
    assert len(contracts.list_contracts(db, b.tenant.id)) == 1
    assert len(documents.list_documents(db, b.tenant.id)) == 1


def test_upload_rejects_other_tenants_contract_and_bad_files(db, two_tenants):
    a, b = two_tenants
    with pytest.raises(NotFound):
        documents.upload(db, a.tenant.id, "x.pdf", b"%PDF", b.contract.id, analyze=False, schedule=print)
    with pytest.raises(InvalidInput):
        documents.upload(db, a.tenant.id, "x.txt", b"hello", None, analyze=False, schedule=print)


def test_accounts_login_logout_and_me(db):
    from app import auth
    from app.models import User

    t = new_tenant(db, "Acme")
    email = f"{uuid.uuid4().hex}@example.test"
    db.add(User(tenant_id=t.id, email=email, name="Ada", password_hash=auth.hash_password("pw-123456")))
    db.commit()
    ip = f"10.0.0.{uuid.uuid4().int % 250}"

    with pytest.raises(InvalidCredentials):
        accounts.login(db, email, "wrong", ip)
    user, token = accounts.login(db, email.upper(), "pw-123456", ip)
    assert (user.email, user.name, user.organisation) == (email, "Ada", "Acme") and token

    with pytest.raises(NotSignedIn):
        accounts.current_user(db, None)
    accounts.logout(db, token)
    accounts.logout(db, None)  # signed-out logout is a no-op


# --- errors reach the client as status codes -----------------------------------------------------


def test_controller_errors_become_http_statuses(client, headers):
    r = client.get(f"/api/v1/documents/{uuid.uuid4()}", headers=headers)
    assert (r.status_code, r.json()) == (404, {"detail": "Document not found"})
    r = client.get(f"/api/v1/contracts/{uuid.uuid4()}", headers=headers)
    assert (r.status_code, r.json()) == (404, {"detail": "Contract not found"})
    r = client.post(f"/api/v1/findings/{uuid.uuid4()}/review", headers=headers, json={"decision": "approve"})
    assert (r.status_code, r.json()) == (404, {"detail": "Finding not found"})
    client.cookies.clear()
    assert client.get("/api/v1/auth/me").status_code == 401
