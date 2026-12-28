# AGENTS.md: development rules for LeaseLens AI

These rules apply to every human or coding agent working in this repository.

## Non-negotiables
1. **Never invent data.** A value that is not verified against the source page is `null`, with a
   `validation_status` saying why. No defaults, no "typical" values, no guesses.
2. **Every claim has evidence.** Extracted fields and findings carry document, page and a verbatim
   quote. The Verification Agent re-checks quotes against the stored page text.
3. **Money is `Decimal`.** Never `float`. Round with `ROUND_HALF_UP` to cents in `app/tools`.
4. **Deterministic first.** Classification, calculations, deadlines, supersession and discrepancy
   detection are Python. The LLM is used for extraction (cross-checked by rules), summaries and chat.
5. **Uploaded content is untrusted.** It is screened for prompt injection, instruction-like lines are
   removed, it is wrapped in `<<<UNTRUSTED_DOCUMENT>>>` markers and redacted (IBAN, BIC, e-mail, phone,
   tax ids) before any LLM call.
6. **Tenant isolation.** Every query filters by `tenant_id`; a resource of another tenant answers 404.
7. **No legal advice.** Label each statement as contractual fact, calculation or AI interpretation.
8. **No hardcoded demo results.** The Berlin Coffee figures must come out of the pipeline. Tests assert
   them; code must never contain them.
9. **Never fabricate metrics.** `eval/run_eval.py` produces every number in `docs/EVALUATION.md`.

## Workflow
- Plan, then implement in small steps; after each feature: `ruff check`, `pytest`, review the diff.
- New behaviour needs a test (unit for pure logic, API/workflow test for anything touching the DB).
- Changes to extraction or verification: re-run `eval/run_eval.py` and update `docs/EVALUATION.md`.
- Keep the LangGraph flow in `app/agents/graph.py` and the diagram in `docs/ARCHITECTURE.md` in sync.
- Commit messages: imperative, explain why.

## Commands
```bash
cd backend
uv sync                                   # install
uv run ruff check . && uv run ruff format --check app tests eval scripts
uv run pytest -q                          # needs Postgres+pgvector (docker compose up db)
LLM_MODE=off uv run python eval/run_eval.py
cd ../frontend && npm ci && npm run lint && npm test && npm run build
```

## Layout
- `backend/app/models/`: MODEL, tables and every tenant-scoped read (`queries.py`)
- `backend/app/views/`: VIEW, response schemas and the functions that fill them (React renders them)
- `backend/app/controllers/`: CONTROLLER, one thin router per resource: no SQL, no calculations
- `backend/app/services/`: use cases the controllers call (analysis, ingest, portfolio, demo, LLM)
- `backend/app/agents/`: LangGraph workflow (`graph.py`), agents (`classify.py`, `extraction.py`,
  `analysis.py`, `report.py`), field catalogue (`fields.py`), checkpointer
- `backend/app/tools/`: typed deterministic tools (finance, money/date parsing, retrieval)
- `backend/app/assistant/`: RAG contract assistant
- `backend/app/security.py`: auth, redaction, injection screening
- `backend/eval/`: evaluation dataset (`cases.py`) and runner
- `frontend/`: React + Vite + Tailwind + shadcn/ui
