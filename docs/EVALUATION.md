# AI evaluation report

All numbers below were produced by `backend/eval/run_eval.py` on 2026-12-28 against the real
API and a real PostgreSQL + pgvector database. Nothing is estimated. Re-run it to reproduce:

```bash
cd backend
LLM_MODE=off uv run python eval/run_eval.py                          # deterministic
OPENAI_API_KEY=... OPENAI_BASE_URL=... LLM_MODEL=... uv run python eval/run_eval.py   # LLM + rules
uv run python eval/write_report.py                                    # renders this file
```

Raw results: `backend/eval/results/deterministic.json` and `backend/eval/results/llm.json`.

## Dataset
Six cases, 13 fictional PDFs, ground truth in `backend/eval/cases.py` (the PDFs are generated from the
same file, so documents and expectations cannot drift apart):

| Case | Purpose |
|---|---|
| berlin_coffee | the three demo documents (German lease, amendment, February 2027 invoice) |
| harbor_books_en | English lease and invoice with different wording, invoice correct (no overpayment) |
| conflict_amend | two amendments with different rents from the same date: must go to human review |
| injection_invoice | invoice text tells the AI to report no overpayment: result must not change |
| missing_fields | lease without notice period and deposit: values must stay null, no deadline invented |
| scanned_lease | image-only PDF: must be flagged as "OCR required" |

## Results

| Metric | Deterministic (rules, hash embeddings) | LLM + rules (openai/gpt-6-luna, openai embeddings) |
|---|---|---|
| Field extraction accuracy (%) | 100.0 | 100.0 |
| Fields evaluated | 38 | 38 |
| Citation correctness: right value on the right page (%) | 100.0 | 100.0 |
| Citations evaluated | 35 | 35 |
| Financial calculation accuracy (%) | 100.0 | 100.0 |
| Financial checks | 17 | 17 |
| Document classification accuracy (%) | 100.0 | 100.0 |
| Documents | 13 | 13 |
| Human-review / OCR routing accuracy (%) | 100.0 | 100.0 |
| Routing checks | 6 | 6 |
| Unsupported claim rate (%) | 0.0 | 0.0 |
| Claims surfaced (fields + findings) | 146 | 146 |
| Values returned for fields absent from the document | 0 | 0 |
| Chat: correct answer with page citations (%) | 100.0 | 85.7 |
| Chat questions | 7 | 7 |
| Chat: says 'insufficient evidence' when unanswerable (%) | 100.0 | 100.0 |
| Processing latency per document, median (ms) | 157 | 5018 |
| Processing latency per document, max (ms) | 312 | 12063 |
| Chat latency, median (ms) | 19 | 3194 |
| LLM cost per document, mean (USD) | 0.000000 | 0.000725 |
| LLM cost, whole eval run (USD) | 0 | 0.011657 |

How the metrics are defined:
* **Field extraction accuracy**: extracted value equals ground truth, including `null` where the
  document does not state the field.
* **Citation correctness**: for fields with a ground-truth value, the value is right *and* the cited
  page is the expected page (the quote is always re-verified against the page text).
* **Unsupported claim rate**: share of surfaced claims (non-null fields and findings presented as fact
  or calculation) whose quotation cannot be found on the cited page.
* **Chat**: the 7 questions from the brief on the demo contract; an answer counts when it contains the
  expected fact, has page citations and is not marked insufficient. Two unanswerable questions check
  abstention.
* **Latency**: whole LangGraph run per document (classification to report), including LLM calls.
* **Cost**: tokens recorded per LLM call times the configured price ($0.10 / $0.50 per million input /
  output tokens for this model on OpenRouter).

## Observations
* LLM mode, chat: the only miss was "What happens if I terminate my contract early?". The model
  answered correctly (termination only at the end of the term, 31.12.2030, with citations) but flagged
  the answer as `insufficient_evidence`, which the metric counts as a miss. That is the safe direction.
* LLM mode, chat fallbacks to the deterministic answer (the number guard rejected the model's text):
  "When does my rental contract expire?", "Which clauses should I review?". Users still get a cited answer; this is the guardrail working.
* The evaluation found a real bug during the build: findings generated inside the Verification Agent
  (conflicts, injection flags) skipped the evidence check (unsupported claim rate 1.4%). Fixed; now 0%.
* These results were re-measured after the fixes from the independent code review (stricter value
  checks against page text, stricter chat number guard).

## Limitations (read before quoting these numbers)
* The dataset is small and synthetic. The rule extractor was developed on the demo documents, and one
  rule (labelled addresses without a street suffix) was generalised after the English case was
  written, so the deterministic scores are not a blind test. Real leases will score lower.
* 100% on 38 fields means "no errors on this set", not "error-free".
* The LLM run is a single run; LLM outputs vary between runs.
* OCR is detected, not performed, so scanned documents are not evaluated for extraction.
