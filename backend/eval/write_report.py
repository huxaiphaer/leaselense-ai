"""Render docs/EVALUATION.md from eval/results/{deterministic,llm}.json (no numbers typed by hand)."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LABELS = {
    "field_extraction_accuracy_pct": "Field extraction accuracy (%)",
    "fields_evaluated": "Fields evaluated",
    "citation_correctness_pct": "Citation correctness: right value on the right page (%)",
    "citations_evaluated": "Citations evaluated",
    "financial_accuracy_pct": "Financial calculation accuracy (%)",
    "financial_checks": "Financial checks",
    "classification_accuracy_pct": "Document classification accuracy (%)",
    "documents": "Documents",
    "review_routing_accuracy_pct": "Human-review / OCR routing accuracy (%)",
    "routing_checks": "Routing checks",
    "unsupported_claim_rate_pct": "Unsupported claim rate (%)",
    "claims_surfaced": "Claims surfaced (fields + findings)",
    "hallucinated_values_for_absent_fields": "Values returned for fields absent from the document",
    "chat_answer_with_citation_pct": "Chat: correct answer with page citations (%)",
    "chat_questions": "Chat questions",
    "chat_abstains_when_unanswerable_pct": "Chat: says 'insufficient evidence' when unanswerable (%)",
    "latency_ms_per_document_median": "Processing latency per document, median (ms)",
    "latency_ms_per_document_max": "Processing latency per document, max (ms)",
    "chat_latency_ms_median": "Chat latency, median (ms)",
    "llm_cost_usd_per_document_mean": "LLM cost per document, mean (USD)",
    "llm_cost_usd_total": "LLM cost, whole eval run (USD)",
}


def main() -> None:
    det = json.loads((ROOT / "eval/results/deterministic.json").read_text())
    llm = json.loads((ROOT / "eval/results/llm.json").read_text())
    rows = "\n".join(f"| {v} | {det['metrics'][k]} | {llm['metrics'][k]} |" for k, v in LABELS.items())
    chat = llm["cases"]["berlin_coffee"]["chat"][:7]
    fallback = [q["q"] for q in chat if q.get("mode") == "deterministic"]
    template = (ROOT / "eval/EVALUATION.template.md").read_text()
    out = (
        template.replace("{{ROWS}}", rows)
        .replace("{{DATE}}", llm["run_at"][:10])
        .replace("{{MODEL}}", str(llm["model"]))
        .replace("{{EMB}}", llm["embeddings"])
        .replace("{{FALLBACK}}", ", ".join(f'"{q}"' for q in fallback) or "none")
    )
    (ROOT.parent / "docs/EVALUATION.md").write_text(out)
    print("wrote docs/EVALUATION.md")


if __name__ == "__main__":
    main()
