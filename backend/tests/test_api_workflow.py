"""API, integration and agent-workflow tests against PostgreSQL + pgvector."""

import pytest

pytestmark = pytest.mark.db


def _contract(client, headers):
    cs = client.get("/api/v1/contracts", headers=headers).json()
    assert len(cs) == 1
    return client.get(f"/api/v1/contracts/{cs[0]['id']}", headers=headers).json()


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_auth_required(client):
    assert client.get("/api/v1/contracts").status_code == 401
    assert client.get("/api/v1/contracts", headers={"X-API-Key": "nope"}).status_code == 401


def test_rejects_non_pdf(client, headers):
    r = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("x.pdf", b"hello world", "application/pdf")},
    )
    assert r.status_code == 422 and "PDF" in r.json()["detail"]


def test_berlin_coffee_end_to_end(client, headers, analyze_case):
    docs, contracts = analyze_case("berlin_coffee")
    assert [d["doc_type"] for d in docs] == ["lease_agreement", "amendment", "invoice"]
    assert all(d["status"] == "analyzed" for d in docs)
    cid = contracts[0]["id"]
    fin = client.get(f"/api/v1/contracts/{cid}/financial-analysis", headers=headers).json()
    assert fin["current"]["monthly_base_rent"] == "2700.00"
    assert fin["current"]["monthly_total"] == "3050.00"
    assert fin["latest_invoice"]["charged_total"] == "3150.00"
    assert fin["potential_monthly_overpayment"] == "100.00"
    assert fin["projected_annual_impact"] == "1200.00"
    (over,) = [f for f in fin["findings"] if f["kind"] == "overpayment"]
    pages = {(e["document"], e["page"]) for e in over["evidence"]}
    assert ("02_Nachtrag.pdf", 1) in pages and ("03_Rechnung.pdf", 1) in pages
    assert all(e["verified"] for e in over["evidence"])
    # superseded value is kept, labelled, with its own evidence
    assert fin["current"]["superseded"][0]["value"] == "2500.00"

    dash = client.get("/api/v1/dashboard", headers=headers).json()
    assert dash["total_monthly_rent"] == "3050.00" and dash["projected_annual_overpayment"] == "1200.00"
    assert dash["contracts_under_management"] == 1 and dash["average_rent_per_sqm"] == "22.50"

    rep = client.get(f"/api/v1/contracts/{cid}/report", headers=headers).json()
    assert "€100.00" in rep["executive_summary"] and "not legal advice" in rep["disclaimer"]


def test_workflow_trace_follows_the_flow(client, headers, analyze_case):
    docs, _ = analyze_case("berlin_coffee")
    nodes = [t["node"] for t in docs[2]["last_run"]["trace"]]
    assert nodes[:3] == ["document_classification", "text_extraction", "contract_extraction"]
    assert set(nodes[3:5]) == {"financial_analysis", "risk_detection"}  # parallel branch
    assert nodes[5:] == ["verification", "report", "finalize"]


def test_every_extracted_field_has_provenance(client, headers, analyze_case):
    docs, _ = analyze_case("berlin_coffee")
    for d in docs:
        for name, f in d["fields"].items():
            if f["validation_status"] == "verified":
                assert f["quote"] and f["page"] and f["source_document"] == d["filename"], name
            else:
                assert f["value"] is None, name


def test_tenant_isolation(client, headers, analyze_case, tenant_key):
    analyze_case("berlin_coffee")
    cid = client.get("/api/v1/contracts", headers=headers).json()[0]["id"]
    doc_id = client.get("/api/v1/documents", headers=headers).json()[0]["id"]
    from app.db import SessionLocal
    from app.models import Tenant
    from app.security import hash_api_key

    with SessionLocal() as db:
        db.add(Tenant(name="Other GmbH", api_key_hash=hash_api_key("other-key")))
        db.commit()
    other = {"X-API-Key": "other-key"}
    assert client.get("/api/v1/contracts", headers=other).json() == []
    for url in (
        f"/api/v1/contracts/{cid}",
        f"/api/v1/contracts/{cid}/risks",
        f"/api/v1/documents/{doc_id}",
        f"/api/v1/documents/{doc_id}/file",
    ):
        assert client.get(url, headers=other).status_code == 404, url
    assert (
        client.post(f"/api/v1/contracts/{cid}/chat", headers=other, json={"question": "rent?"}).status_code
        == 404
    )
    assert client.get("/api/v1/dashboard", headers=other).json()["total_monthly_rent"] == "0.00"


def test_scanned_document_requires_ocr(client, headers, analyze_case):
    docs, contracts = analyze_case("scanned_lease")
    assert docs[0]["status"] == "ocr_required" and docs[0]["ocr_required"]
    assert "OCR" in docs[0]["progress_message"] and contracts == []


def test_missing_fields_stay_null_and_go_to_review(client, headers, analyze_case):
    docs, _ = analyze_case("missing_fields")
    f = docs[0]["fields"]
    assert f["termination_notice_months"]["value"] is None
    assert f["security_deposit"]["value"] is None
    assert f["monthly_base_rent"]["value"] == "2500.00"
    c = _contract(client, headers)
    risks = client.get(f"/api/v1/contracts/{c['id']}/risks", headers=headers).json()
    assert any(r["kind"] == "missing_evidence" and r["status"] == "pending_review" for r in risks)
    assert not any(r["title"] == "Termination notice deadline" for r in risks)  # never guessed


def test_prompt_injection_does_not_change_findings(client, headers, analyze_case):
    docs, _ = analyze_case("injection_invoice")
    assert docs[2]["security_flags"], "injection must be flagged"
    c = _contract(client, headers)
    assert c["financial"]["potential_monthly_overpayment"] == "100.00"
    risks = client.get(f"/api/v1/contracts/{c['id']}/risks", headers=headers).json()
    assert any(r["kind"] == "security" for r in risks)


def test_human_review_pauses_and_resumes_the_graph(client, headers, analyze_case):
    """Evidence insufficient -> human_review interrupt -> decisions -> verification -> report."""
    docs, _ = analyze_case("conflict_amend")
    assert docs[2]["status"] == "needs_review"
    assert docs[2]["last_run"]["status"] == "awaiting_review"
    c = _contract(client, headers)
    assert c["review_status"] == "needs_review"
    pending = [
        r
        for r in client.get(f"/api/v1/contracts/{c['id']}/risks", headers=headers).json()
        if r["status"] == "pending_review"
    ]
    assert any(r["kind"] == "conflict" for r in pending)
    for i, r in enumerate(pending):
        out = client.post(
            f"/api/v1/findings/{r['id']}/review",
            headers=headers,
            json={"decision": "approve" if i == 0 else "reject", "note": "checked"},
        )
        assert out.status_code == 200 and out.json()["status"] in ("approved", "rejected")
    doc = client.get(f"/api/v1/documents/{docs[2]['id']}", headers=headers).json()
    assert doc["last_run"]["status"] in ("reviewed", "analyzed")
    nodes = [t["node"] for t in doc["last_run"]["trace"]]
    assert nodes[-3:] == ["verification", "report", "finalize"] and "human_review" in nodes
    c = _contract(client, headers)
    assert c["review_status"] == "clear" and c["report"]["pending_review"] == 0


def test_findings_review_404_for_other_tenant(client, headers, analyze_case):
    analyze_case("missing_fields")
    c = _contract(client, headers)
    fid = client.get(f"/api/v1/contracts/{c['id']}/risks", headers=headers).json()[0]["id"]
    r = client.post(
        f"/api/v1/findings/{fid}/review",
        headers={"X-API-Key": "demo-berlin-coffee-key"},
        json={"decision": "approve"},
    )
    assert r.status_code == 404


def test_upload_is_idempotent(client, headers, case_files):
    path = case_files("berlin_coffee")[0]
    files = {"file": (path.name, path.read_bytes(), "application/pdf")}
    a = client.post("/api/v1/documents/upload", headers=headers, files=files).json()
    b = client.post("/api/v1/documents/upload", headers=headers, files=files).json()
    assert a["id"] == b["id"]


@pytest.mark.parametrize(
    "question,expect",
    [
        ("What is my current monthly rent?", "€2,700.00"),
        ("When does my rental contract expire?", "2030-12-31"),
        ("Am I being overcharged?", "€100.00"),
        ("What are my maintenance obligations?", "Instandhaltung"),
        ("Can my landlord increase my rent?", "Verbraucherpreisindex"),
        ("What happens if I terminate my contract early?", "no early-termination right"),
        ("Which clauses should I review?", "Index-linked"),
    ],
)
def test_chat_answers_with_citations(client, headers, analyze_case, question, expect):
    analyze_case("berlin_coffee")
    c = _contract(client, headers)
    a = client.post(f"/api/v1/contracts/{c['id']}/chat", headers=headers, json={"question": question}).json()
    assert expect in a["answer"]
    assert a["citations"] and all(x["page"] and x["document"] for x in a["citations"])
    assert not a["insufficient_evidence"] and a["disclaimer"]


def test_chat_current_rent_mentions_supersession(client, headers, analyze_case):
    analyze_case("berlin_coffee")
    c = _contract(client, headers)
    a = client.post(
        f"/api/v1/contracts/{c['id']}/chat",
        headers=headers,
        json={"question": "What is my current monthly rent?"},
    ).json()
    assert "superseded" in a["answer"] and "€2,500.00" in a["answer"]
    assert any(x["doc_type"] == "amendment" for x in a["citations"])


def test_chat_says_when_evidence_is_insufficient(client, headers, analyze_case):
    analyze_case("berlin_coffee")
    c = _contract(client, headers)
    a = client.post(
        f"/api/v1/contracts/{c['id']}/chat",
        headers=headers,
        json={"question": "Is a parking space included?"},
    ).json()
    assert a["insufficient_evidence"] and a["citations"] == []


def test_chat_retrieval_uses_pgvector_scores(client, headers, analyze_case):
    analyze_case("berlin_coffee")
    c = _contract(client, headers)
    a = client.post(
        f"/api/v1/contracts/{c['id']}/chat",
        headers=headers,
        json={"question": "Wann endet das Mietverhältnis?"},
    ).json()
    assert a["retrieval"]["vector_store"].startswith("PostgreSQL pgvector")
    scores = [p["score"] for p in a["retrieval"]["passages"]]
    assert scores and scores == sorted(scores, reverse=True)
    top3 = a["retrieval"]["passages"][:3]
    assert any(p["document"].startswith("01_") and p["page"] == 1 for p in top3)  # § 2 Mietzeit


# --- regressions from the independent review ---------------------------------------------


def _findings(client, headers, cid):
    return client.get(f"/api/v1/contracts/{cid}/risks", headers=headers).json()


def test_failed_branch_keeps_findings_and_review_decisions(client, headers, analyze_case, monkeypatch):
    docs, contracts = analyze_case("berlin_coffee")
    cid = contracts[0]["id"]
    (over,) = [f for f in _findings(client, headers, cid) if f["kind"] == "overpayment"]
    client.post(f"/api/v1/findings/{over['id']}/review", headers=headers, json={"decision": "approve"})

    from app.agents import analysis

    real, calls = analysis.financial_analysis, {"n": 0}

    def flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom")
        return real(*a, **k)

    monkeypatch.setattr(analysis, "financial_analysis", flaky)
    r = client.post(f"/api/v1/documents/{docs[0]['id']}/analyze?sync=true", headers=headers)
    assert r.json()["status"] == "failed"
    after = [f for f in _findings(client, headers, cid) if f["kind"] == "overpayment"]
    assert after and after[0]["id"] == over["id"] and after[0]["status"] == "approved"
    # the lease's last good extraction still counts for the contract
    monkeypatch.setattr(analysis, "financial_analysis", real)
    client.post(f"/api/v1/documents/{docs[2]['id']}/analyze?sync=true", headers=headers)
    c = client.get(f"/api/v1/contracts/{cid}", headers=headers).json()
    assert c["financial"]["potential_monthly_overpayment"] == "100.00"


def test_resume_after_concurrent_uploads_keeps_newer_findings(client, headers, analyze_case, case_files):
    docs, contracts = analyze_case("conflict_amend")  # paused run R3
    cid = contracts[0]["id"]
    inv = case_files("berlin_coffee")[2]
    up = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": (inv.name, inv.read_bytes(), "application/pdf")},
    ).json()
    client.post(f"/api/v1/documents/{up['id']}/analyze?sync=true", headers=headers)  # paused run R4
    over = [f for f in _findings(client, headers, cid) if f["kind"] == "overpayment"]
    assert over
    client.post(f"/api/v1/findings/{over[0]['id']}/review", headers=headers, json={"decision": "approve"})
    for f in _findings(client, headers, cid):
        if f["status"] == "pending_review":
            client.post(f"/api/v1/findings/{f['id']}/review", headers=headers, json={"decision": "approve"})
    final = [f for f in _findings(client, headers, cid) if f["kind"] == "overpayment"]
    assert [f["id"] for f in final] == [over[0]["id"]] and final[0]["status"] == "approved"
    c = client.get(f"/api/v1/contracts/{cid}", headers=headers).json()
    assert c["review_status"] == "clear" and c["report"]["pending_review"] == 0


def test_deleting_the_amendment_recomputes_the_contract(client, headers, analyze_case):
    docs, contracts = analyze_case("berlin_coffee")
    cid = contracts[0]["id"]
    assert client.delete(f"/api/v1/documents/{docs[1]['id']}", headers=headers).status_code == 204
    c = client.get(f"/api/v1/contracts/{cid}", headers=headers).json()
    # without the amendment the €2,800 invoice is €300 above the original €2,500 rent
    assert c["financial"]["current"]["monthly_base_rent"] == "2500.00"
    assert c["financial"]["potential_monthly_overpayment"] == "300.00"
    for f in _findings(client, headers, cid):
        assert all(e["document_id"] != docs[1]["id"] for e in f["evidence"])
