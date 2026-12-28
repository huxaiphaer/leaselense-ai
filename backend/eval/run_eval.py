"""Run the evaluation dataset through the real API and measure quality, latency and cost.

    DATABASE_URL=... LLM_MODE=off uv run python eval/run_eval.py          # deterministic
    DATABASE_URL=... OPENAI_API_KEY=... uv run python eval/run_eval.py    # LLM + rules

Writes eval/results/<mode>.json and eval/results/<mode>.md. Nothing here is estimated: every
number comes from this run."""

import json
import os
import statistics
import sys
import tempfile
import time
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "eval"), str(ROOT / "scripts")]

from cases import CASES, build_case  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import func, select  # noqa: E402

from app.agents import graph  # noqa: E402
from app.agents.extraction import quote_on_page  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AnalysisRun, LLMCall, Tenant  # noqa: E402
from app.security import hash_api_key  # noqa: E402

TODAY = date(2026, 12, 28)
CHAT = [
    ("What is my current monthly rent?", ["2,700", "2700"]),
    ("When does my rental contract expire?", ["2030", "31.12.2030", "December 31"]),
    ("Am I being overcharged?", ["100"]),
    ("Can my landlord increase my rent?", ["index", "Index", "VPI", "Verbraucherpreisindex"]),
    ("What are my maintenance obligations?", ["3,000", "3.000", "Instandhaltung", "maintenance"]),
    ("Which clauses should I review?", ["index", "Index", "renew", "Renew"]),
    ("What happens if I terminate my contract early?", ["2030", "early", "vorzeitig"]),
]
UNANSWERABLE = ["Is a parking space included in the lease?", "What is the landlord's bank's credit rating?"]


def norm(v):
    if v is None:
        return None
    try:
        return str(Decimal(str(v)).quantize(Decimal("0.01")))
    except Exception:  # noqa: BLE001
        return str(v).strip().lower()


def main() -> None:
    s = get_settings()
    mode = "llm" if s.llm_enabled else "deterministic"
    orig = graph.run_document_analysis
    from app.services import analysis as analysis_service

    analysis_service.run_document_analysis = lambda db, d, today=None: orig(db, d, TODAY)
    out = {
        "mode": mode,
        "model": s.llm_model if s.llm_enabled else None,
        "embeddings": "openai" if s.use_remote_embeddings else "hash",
        "run_at": datetime.now(UTC).isoformat(),
        "cases": {},
    }
    fields_total = fields_ok = cit_total = cit_ok = 0
    fin_total = fin_ok = cls_total = cls_ok = route_total = route_ok = 0
    claims = unsupported = hallucinated = 0
    doc_latency, doc_cost, chat_latency = [], [], []
    chat_ok = chat_total = 0
    abstain_ok = abstain_total = 0
    tmp = Path(tempfile.mkdtemp())
    with TestClient(app) as client:
        for name, case in CASES.items():
            key = f"eval-{uuid.uuid4()}"
            with SessionLocal() as db:
                t = Tenant(name=f"eval {name}", api_key_hash=hash_api_key(key))
                db.add(t)
                db.commit()
                tenant_id = t.id
            h = {"X-API-Key": key}
            exp = case["expected"]
            res = {"documents": [], "errors": []}
            docs = []
            for path in build_case(name, tmp / name):
                up = client.post(
                    "/api/v1/documents/upload",
                    headers=h,
                    files={"file": (path.name, path.read_bytes(), "application/pdf")},
                ).json()
                if up["status"] == "uploaded":
                    client.post(f"/api/v1/documents/{up['id']}/analyze?sync=true", headers=h)
                d = client.get(f"/api/v1/documents/{up['id']}", headers=h).json()
                docs.append(d)
                pages = {}
                for n in range(1, d["page_count"] + 1):
                    r = client.get(f"/api/v1/documents/{d['id']}/pages/{n}", headers=h)
                    if r.status_code == 200:
                        pages[n] = r.json()["text"]
                with SessionLocal() as db:
                    lat = db.scalar(
                        select(func.sum(AnalysisRun.latency_ms)).where(AnalysisRun.document_id == d["id"])
                    )
                    cost = db.scalar(
                        select(func.coalesce(func.sum(LLMCall.cost_usd), 0)).where(
                            LLMCall.document_id == d["id"]
                        )
                    )
                    tokens = db.execute(
                        select(
                            func.coalesce(func.sum(LLMCall.prompt_tokens), 0),
                            func.coalesce(func.sum(LLMCall.completion_tokens), 0),
                        ).where(LLMCall.document_id == d["id"])
                    ).one()
                if lat:
                    doc_latency.append(lat)
                    doc_cost.append(Decimal(cost))
                # claims = every non-null value we surface
                for f in d["fields"].values():
                    if f["value"] is None:
                        continue
                    claims += 1
                    if not (
                        f["quote"] and f["page"] in pages and quote_on_page(f["quote"], pages[f["page"]])
                    ):
                        unsupported += 1
                res["documents"].append(
                    {
                        "filename": d["filename"],
                        "doc_type": d["doc_type"],
                        "status": d["status"],
                        "latency_ms": lat,
                        "cost_usd": str(cost),
                        "prompt_tokens": tokens[0],
                        "completion_tokens": tokens[1],
                    }
                )
            for d, expected_type in zip(docs, exp["doc_types"], strict=True):
                cls_total += 1
                cls_ok += d["doc_type"] == expected_type or (
                    expected_type is None and d["doc_type"] in (None, "unknown")
                )
            by_name = {d["filename"]: d for d in docs}
            field_rows = []
            for fname, expected_fields in exp.get("fields", {}).items():
                fields = by_name[fname]["fields"]
                for field, (value, page) in expected_fields.items():
                    got = fields.get(field, {})
                    ok = norm(got.get("value")) == norm(value)
                    fields_total += 1
                    fields_ok += ok
                    if value is None and got.get("value") is not None:
                        hallucinated += 1
                    if value is not None:
                        cit_total += 1
                        cit_ok += got.get("page") == page and ok
                    field_rows.append(
                        {
                            "doc": fname,
                            "field": field,
                            "expected": value,
                            "got": got.get("value"),
                            "page": got.get("page"),
                            "expected_page": page,
                            "ok": ok,
                            "status": got.get("validation_status"),
                            "method": got.get("method"),
                        }
                    )
            res["fields"] = field_rows
            contracts = client.get("/api/v1/contracts", headers=h).json()
            if exp.get("status"):
                route_total += 1
                route_ok += docs[0]["status"] == exp["status"]
            if contracts:
                c = client.get(f"/api/v1/contracts/{contracts[0]['id']}", headers=h).json()
                fin = c["financial"]
                risks = client.get(f"/api/v1/contracts/{c['id']}/risks", headers=h).json()
                got_fin = {
                    "monthly_base_rent": fin["current"].get("monthly_base_rent"),
                    "monthly_total": fin["current"].get("monthly_total"),
                    "charged_total": (fin.get("latest_invoice") or {}).get("charged_total"),
                    "monthly_overpayment": fin.get("potential_monthly_overpayment"),
                    "annual_impact": fin.get("projected_annual_impact"),
                }
                for k, v in exp.get("financial", {}).items():
                    fin_total += 1
                    fin_ok += norm(got_fin[k]) == norm(v)
                res["financial"] = {"expected": exp.get("financial"), "got": got_fin}
                for k, kind in (
                    ("overpayment_findings", "overpayment"),
                    ("conflict_findings", "conflict"),
                    ("security_findings", "security"),
                ):
                    if k in exp:
                        fin_total += 1
                        fin_ok += sum(r["kind"] == kind for r in risks) == exp[k]
                for r in risks:
                    if r["kind"] == "missing_evidence":
                        continue
                    claims += 1
                    if r["basis"] != "ai_interpretation" and not all(
                        e.get("verified") for e in r["evidence"]
                    ):
                        unsupported += 1
                if "review_required" in exp:
                    route_total += 1
                    route_ok += (
                        c["review_status"] == "needs_review"
                        or any(r["status"] == "pending_review" for r in risks)
                    ) == exp["review_required"]
                res["review_status"] = c["review_status"]
                res["findings"] = [
                    {"kind": r["kind"], "title": r["title"], "status": r["status"]} for r in risks
                ]
                if name == "berlin_coffee":
                    res["chat"] = []
                    for q, keys in CHAT:
                        t0 = time.perf_counter()
                        a = client.post(
                            f"/api/v1/contracts/{c['id']}/chat", headers=h, json={"question": q}
                        ).json()
                        chat_latency.append(int((time.perf_counter() - t0) * 1000))
                        cited = bool(a["citations"]) and all(x["page"] for x in a["citations"])
                        hit = any(k in a["answer"] for k in keys)
                        chat_total += 1
                        chat_ok += cited and hit and not a["insufficient_evidence"]
                        res["chat"].append(
                            {
                                "q": q,
                                "ok": cited and hit,
                                "citations": len(a["citations"]),
                                "mode": a["mode"],
                                "answer": a["answer"][:500],
                            }
                        )
                    for q in UNANSWERABLE:
                        t0 = time.perf_counter()
                        a = client.post(
                            f"/api/v1/contracts/{c['id']}/chat", headers=h, json={"question": q}
                        ).json()
                        chat_latency.append(int((time.perf_counter() - t0) * 1000))
                        abstain_total += 1
                        abstain_ok += a["insufficient_evidence"]
                        res["chat"].append(
                            {"q": q, "ok": a["insufficient_evidence"], "answer": a["answer"][:300]}
                        )
            with SessionLocal() as db:
                res["llm_cost_usd_case"] = str(
                    db.scalar(
                        select(func.coalesce(func.sum(LLMCall.cost_usd), 0)).where(
                            LLMCall.tenant_id == tenant_id
                        )
                    )
                )
            out["cases"][name] = res

    def pct(a, b):
        return round(100 * a / b, 1) if b else None

    out["metrics"] = {
        "field_extraction_accuracy_pct": pct(fields_ok, fields_total),
        "fields_evaluated": fields_total,
        "citation_correctness_pct": pct(cit_ok, cit_total),
        "citations_evaluated": cit_total,
        "financial_accuracy_pct": pct(fin_ok, fin_total),
        "financial_checks": fin_total,
        "classification_accuracy_pct": pct(cls_ok, cls_total),
        "documents": cls_total,
        "review_routing_accuracy_pct": pct(route_ok, route_total),
        "routing_checks": route_total,
        "unsupported_claim_rate_pct": pct(unsupported, claims),
        "claims_surfaced": claims,
        "hallucinated_values_for_absent_fields": hallucinated,
        "chat_answer_with_citation_pct": pct(chat_ok, chat_total),
        "chat_questions": chat_total,
        "chat_abstains_when_unanswerable_pct": pct(abstain_ok, abstain_total),
        "latency_ms_per_document_median": int(statistics.median(doc_latency)) if doc_latency else None,
        "latency_ms_per_document_max": max(doc_latency) if doc_latency else None,
        "chat_latency_ms_median": int(statistics.median(chat_latency)) if chat_latency else None,
        "llm_cost_usd_per_document_mean": str(round(sum(doc_cost) / len(doc_cost), 6)) if doc_cost else "0",
        "llm_cost_usd_total": str(sum(Decimal(c["llm_cost_usd_case"]) for c in out["cases"].values())),
    }
    dest = ROOT / "eval" / "results"
    dest.mkdir(exist_ok=True)
    (dest / f"{mode}.json").write_text(json.dumps(out, indent=2, ensure_ascii=False, default=str))
    lines = [
        f"## Mode: {mode}"
        + (
            f" ({out['model']}, embeddings {out['embeddings']})"
            if out["model"]
            else f" (embeddings {out['embeddings']})"
        ),
        "",
        f"Run at {out['run_at']}",
        "",
        "| Metric | Value |",
        "|---|---|",
    ]
    lines += [f"| {k} | {v} |" for k, v in out["metrics"].items()]
    lines += ["", "Failed field checks:", ""]
    for cname, r in out["cases"].items():
        for f in r.get("fields", []):
            if not f["ok"]:
                lines.append(
                    f"- {cname} / {f['doc']} / {f['field']}: expected {f['expected']!r}, got "
                    f"{f['got']!r} ({f['status']})"
                )
        for q in r.get("chat", []):
            if not q["ok"]:
                lines.append(f"- {cname} chat: {q['q']!r} did not meet the check: {q['answer'][:160]!r}")
    (dest / f"{mode}.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    os.environ.setdefault("PYTHONHASHSEED", "0")
    main()
