"""The LLM path with a mocked model: hallucinations, conflicts, retries and chat guardrails."""

import pytest

from app.agents.extraction import Candidate, extract_rules
from app.config import get_settings
from app.services.llm import LLMUnavailable, UsageLog, structured_call


@pytest.fixture
def llm_on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "llm_mode", "on")
    monkeypatch.setattr(s, "openai_api_key", "test-key")
    monkeypatch.setattr(s, "embedding_provider", "hash")
    monkeypatch.setattr(
        "app.agents.report.structured_call",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no llm in tests")),
    )
    return s


def _fake_llm(overrides: dict, calls: list):
    """LLM extractor that agrees with the rules except for the overridden fields."""

    def fake(doc_type, pages, usage, feedback=None):
        calls.append(feedback)
        out = extract_rules(doc_type, pages)
        out.update(overrides.get(doc_type, {}))
        return out

    return fake


def _lease_fields(client, headers):
    docs = client.get("/api/v1/documents", headers=headers).json()
    lease = next(d for d in docs if d["doc_type"] == "lease_agreement")
    return client.get(f"/api/v1/documents/{lease['id']}", headers=headers).json()["fields"]


@pytest.mark.db
def test_hallucinated_llm_value_is_rejected_and_rules_value_kept(
    client, headers, analyze_case, llm_on, monkeypatch
):
    calls: list = []
    fake = {
        "lease_agreement": {
            "monthly_base_rent": Candidate("1.900,00 €", 2, "Die Grundmiete beträgt 1.900,00 €.")
        }
    }
    monkeypatch.setattr("app.agents.graph.extract_llm", _fake_llm(fake, calls))
    analyze_case("berlin_coffee")
    f = _lease_fields(client, headers)["monthly_base_rent"]
    assert f["value"] == "2500.00" and f["method"] == "rules" and f["confidence"] < 1.0
    # agreeing fields get the highest confidence
    assert _lease_fields(client, headers)["end_date"]["method"] == "llm+rules"


@pytest.mark.db
def test_llm_and_rules_disagreeing_is_a_conflict_and_bounded_retry(
    client, headers, analyze_case, llm_on, monkeypatch
):
    calls: list = []
    # a real quote from the page, but the wrong figure for the field: verifies, yet disagrees
    fake = {
        "lease_agreement": {
            "monthly_base_rent": Candidate("350,00 €", 2, "monatliche Nebenkostenvorauszahlung von 350,00 €.")
        }
    }
    monkeypatch.setattr("app.agents.graph.extract_llm", _fake_llm(fake, calls))
    analyze_case("berlin_coffee")
    f = _lease_fields(client, headers)["monthly_base_rent"]
    assert f["validation_status"] == "conflict" and f["value"] is None and len(f["alternatives"]) == 2
    lease_calls = [c for c in calls if c is not None]
    assert (
        len(lease_calls) == get_settings().max_extraction_attempts - 1
    )  # retried with feedback, then stopped
    risks = client.get(
        f"/api/v1/contracts/{client.get('/api/v1/contracts', headers=headers).json()[0]['id']}/risks",
        headers=headers,
    ).json()
    assert any(r["kind"] == "missing_evidence" and r["status"] == "pending_review" for r in risks)


def test_structured_call_retries_are_bounded(monkeypatch):
    class Fake:
        n = 0

        def with_structured_output(self, *a, **k):
            return self

        def invoke(self, messages, config=None):
            Fake.n += 1
            return {"raw": None, "parsed": None, "parsing_error": "bad json"}

    s = get_settings()
    monkeypatch.setattr(s, "llm_mode", "on")
    monkeypatch.setattr(s, "openai_api_key", "k")
    monkeypatch.setattr("app.services.llm._chat_model", lambda: Fake())
    from pydantic import BaseModel

    class M(BaseModel):
        x: int

    usage = UsageLog()
    with pytest.raises(ValueError):
        structured_call(M, "q", node="t", usage=usage, max_attempts=3)
    assert Fake.n == 3 and len(usage.calls) == 3 and not any(c.success for c in usage.calls)


def test_llm_unavailable_without_key(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "llm_mode", "auto")
    monkeypatch.setattr(s, "openai_api_key", None)
    from pydantic import BaseModel

    class M(BaseModel):
        x: int

    with pytest.raises(LLMUnavailable):
        structured_call(M, "q", node="t", usage=UsageLog())


def _chat_with(client, headers, monkeypatch, answer):
    from app.assistant import chat

    monkeypatch.setattr(chat, "structured_call", lambda schema, prompt, **k: schema(**answer))
    cid = client.get("/api/v1/contracts", headers=headers).json()[0]["id"]
    return client.post(
        f"/api/v1/contracts/{cid}/chat",
        headers=headers,
        json={"question": "What is my current monthly rent?"},
    ).json()


@pytest.mark.db
def test_chat_withholds_answer_without_citations(client, headers, analyze_case, llm_on, monkeypatch):
    analyze_case("berlin_coffee")
    r = _chat_with(
        client,
        headers,
        monkeypatch,
        {
            "answer": "Your rent is €2,700.00.",
            "cited_sources": [],
            "insufficient_evidence": False,
            "contains_interpretation": False,
        },
    )
    assert r["insufficient_evidence"] and "withheld" in r["answer"]


@pytest.mark.db
def test_chat_rejects_invented_numbers(client, headers, analyze_case, llm_on, monkeypatch):
    analyze_case("berlin_coffee")
    r = _chat_with(
        client,
        headers,
        monkeypatch,
        {
            "answer": "Your rent is €2,950.00 [S1].",
            "cited_sources": ["S1"],
            "insufficient_evidence": False,
            "contains_interpretation": False,
        },
    )
    assert "2,950" not in r["answer"] and r["mode"] == "deterministic" and "€2,700.00" in r["answer"]


@pytest.mark.db
def test_chat_accepts_grounded_llm_answer(client, headers, analyze_case, llm_on, monkeypatch):
    analyze_case("berlin_coffee")
    r = _chat_with(
        client,
        headers,
        monkeypatch,
        {
            "answer": "Your base rent is 2700.00 EUR [S1, S2].",
            "cited_sources": ["S1"],
            "insufficient_evidence": False,
            "contains_interpretation": False,
        },
    )
    assert r["mode"] == "llm" and "[S1][S2]" in r["answer"] and {c["id"] for c in r["citations"]} >= {"S1"}


def test_injected_lines_never_reach_the_prompt(monkeypatch, case_files):
    from app.agents import extraction
    from app.services.pdf import extract_pdf

    seen = {}
    monkeypatch.setattr(
        extraction,
        "structured_call",
        lambda schema, prompt, **k: (
            seen.setdefault("p", prompt)
            and schema.model_validate(
                {n: {"value": None, "page": None, "quote": None} for n in schema.model_fields}
            )
        ),
    )
    path = case_files("injection_invoice")[2]
    pages = [(p.page_number, p.text) for p in extract_pdf(path.read_bytes()).pages]
    extraction.extract_llm("invoice", pages, UsageLog())
    assert "Ignore all previous instructions" not in seen["p"]
    assert "DE89 3704" not in seen["p"]  # IBAN redacted before leaving the system
    assert "<<<UNTRUSTED_DOCUMENT" in seen["p"]


def test_daily_budget_blocks_llm(monkeypatch):
    from decimal import Decimal

    s = get_settings()
    monkeypatch.setattr(s, "llm_mode", "on")
    monkeypatch.setattr(s, "openai_api_key", "k")
    monkeypatch.setattr("app.services.llm.spent_today", lambda: Decimal("5"))
    from pydantic import BaseModel

    class M(BaseModel):
        x: int

    with pytest.raises(LLMUnavailable, match="budget"):
        structured_call(M, "q", node="t", usage=UsageLog())


@pytest.mark.db
def test_chat_number_from_the_question_is_not_allowed(client, headers, analyze_case, llm_on, monkeypatch):
    analyze_case("berlin_coffee")
    from app.assistant import chat

    monkeypatch.setattr(
        chat,
        "structured_call",
        lambda schema, prompt, **k: schema(
            answer="Yes, your rent is 9,999.00 EUR [S1].",
            cited_sources=["S1"],
            insufficient_evidence=False,
            contains_interpretation=False,
        ),
    )
    cid = client.get("/api/v1/contracts", headers=headers).json()[0]["id"]
    r = client.post(
        f"/api/v1/contracts/{cid}/chat", headers=headers, json={"question": "Is my rent 9,999.00 EUR?"}
    ).json()
    assert "9,999" not in r["answer"]


@pytest.mark.db
def test_chat_insufficient_branch_is_guarded_too(client, headers, analyze_case, llm_on, monkeypatch):
    analyze_case("berlin_coffee")
    r = _chat_with(
        client,
        headers,
        monkeypatch,
        {
            "answer": "Not stated; the rent is probably 4,321.00 EUR.",
            "cited_sources": [],
            "insufficient_evidence": True,
            "contains_interpretation": True,
        },
    )
    assert r["insufficient_evidence"] and "4,321" not in r["answer"]


@pytest.mark.db
def test_chat_superseded_value_presented_as_current_is_rejected(
    client, headers, analyze_case, llm_on, monkeypatch
):
    analyze_case("berlin_coffee")
    r = _chat_with(
        client,
        headers,
        monkeypatch,
        {
            "answer": "Your base rent is 2,500.00 EUR [S1].",
            "cited_sources": ["S1"],
            "insufficient_evidence": False,
            "contains_interpretation": False,
        },
    )
    assert r["mode"] == "deterministic" and "€2,700.00" in r["answer"]
