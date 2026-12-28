# Implementation plan and progress

## Requirements analysis (summary)
* Users: commercial tenants in Germany (finance/facility managers), German and English documents.
* Core value: know the contractual terms, catch overcharges, never miss deadlines, with evidence.
* Hard constraints: no invented values, citations everywhere, Decimal money, tenant isolation,
  untrusted documents, human approval for uncertain results, no legal advice, measured metrics only.

## Architecture
See [ARCHITECTURE.md](ARCHITECTURE.md) and the ADRs in [adr/](adr/).

## Tasks
| # | Task | Status |
|---|------|--------|
| 1 | Repo layout, AGENTS.md, settings, DB models, Alembic migration (pgvector, HNSW) | done |
| 2 | PDF extraction with page numbers, ligature normalisation, scan detection, language | done |
| 3 | Field catalogue per document type, rule extractor (DE/EN), LLM structured extractor | done |
| 4 | Evidence verification (quote on page, value in quote), self-consistency merge | done |
| 5 | Deterministic tools: rent, annual, per m², charge comparison, overpayment, notice deadline | done |
| 6 | Financial analysis with amendment supersession timeline | done |
| 7 | Risk detection (deadlines, index, renewal, maintenance, deposit, letters) | done |
| 8 | Verification agent (re-check all evidence, conflicts, missing evidence, injection) | done |
| 9 | LangGraph flow: parallel fan-out, evidence gate, interrupt-based human review, retries | done |
| 10 | Report agent with number guard; RAG assistant with citations and abstention | done |
| 11 | REST API + Swagger, tenant auth, demo loader | done |
| 12 | Tests: unit, integration, API, workflow, guardrails, injection, conflicts | done (see CI) |
| 13 | Evaluation dataset + runner, measured report | done ([EVALUATION.md](EVALUATION.md)) |
| 14 | Frontend: dashboard, documents, contract split-screen viewer, financial, assistant, risks, reports | done |
| 15 | Docker, compose, GitHub Actions, Coolify deployment | done |

## Issues found and fixed during the build (from tests, eval and review)
* PDF fonts emit ligatures ("Coﬀee"): NFKC normalisation at extraction.
* A section heading "§ 3 Miete und Nebenkosten" made the rule extractor read the base rent as the
  service charge: headings are skipped and a next-line amount that belongs to another item is ignored.
* Clause summaries from the LLM wrote "€3,000" for "3.000,00 €": number checks compare parsed amounts.
* The evaluation found findings created inside the Verification Agent (conflicts, injection flags)
  that skipped the evidence check: all findings now pass through the same check.
* Chat answers in German for English questions and "[S1, S2]" citation style: prompt + normalisation.
* pgvector HNSW + tenant filter returned too few rows once many tenants existed: iterative scans.
* Independent code review (11 findings, fixed with regression tests): values re-derived from the
  page text instead of the model's quote; a failed parallel branch no longer rebuilds findings; per-contract
  advisory lock and freshness check in verification; only the newest paused run is resumed; months
  must sit next to "Monat/month"; no false invoice-total or lease-conflict findings; amended end dates
  cite the amendment; chat number guard ignores figures from the question and superseded values;
  deleting a document recomputes its contract; phone redaction no longer eats reference numbers.
  The request-size cap is enforced by nginx (20 MB) in front of the API. Not changed: per-node LLM
  call counts in the trace are approximate for the two parallel nodes.

## Not done / next steps
* OCR itself (scans are detected and flagged, not read): add Tesseract or a vision model.
* Sign-in uses server-side sessions (ADR 0006); production would add OIDC and Postgres row-level security.
* Service charge statements are classified and extracted, but the annual settlement check
  (Betriebskostenabrechnung plausibility) is basic.
