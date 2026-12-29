# LeaseLens AI

[![CI](https://github.com/huxaiphaer/leaselense-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/huxaiphaer/leaselense-ai/actions/workflows/ci.yml)

AI-powered commercial lease analysis for tenants in Germany. Upload rental agreements, amendments,
invoices, service charge statements and rent adjustment letters (German or English). LeaseLens
extracts the contract terms **with page-level evidence**, compares invoices with the terms in force,
flags overpayments, risky clauses and deadlines, routes uncertain results to a human, and answers
questions with citations.

> Not legal advice. Contractual facts are quoted from your documents, calculations are deterministic,
> and AI interpretations are labelled as such.

**Live demo:** https://leaselens.pixsar.io (sign-in required, credentials on request)
· Swagger: https://leaselens.pixsar.io/docs

![Dashboard](docs/screenshots/01-dashboard.png)

## What the demo shows (Berlin Coffee GmbH, fictional)
Three German PDFs in `sample_documents/berlin-coffee/`: the lease (€2,500 base rent, €350 service
charges, 120 m², 2026 to 2030, six months' notice), the 1st amendment (base rent €2,700 from
1 January 2027) and the February 2027 invoice (base rent €2,800, service charges €350).

The pipeline computes (none of it is hardcoded; the tests assert it):

| | |
|---|---|
| Contractual base rent in force (Feb 2027) | €2,700 (amendment supersedes €2,500) |
| Expected monthly payment | €3,050 |
| Actually invoiced | €3,150 |
| Potential overpayment | €100 per month |
| Annual impact if repeated | €1,200 |

Each figure links to document, page and the verbatim quotation.

## Architecture
* **Backend:** Python 3.12, FastAPI, Pydantic v2, LangChain + LangGraph, OpenAI-compatible LLM
  (configurable model and base URL), PostgreSQL 16 + pgvector, SQLAlchemy 2 + Alembic, PyMuPDF,
  optional LangSmith tracing.
* **Frontend:** React + TypeScript (Vite), Tailwind CSS, shadcn/ui, Lucide icons, Recharts, react-pdf.
* **Infra:** Docker, Docker Compose, GitHub Actions, Pytest, Ruff. Deployed on Coolify.

Workflow (LangGraph, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for all diagrams):

```mermaid
flowchart TD
    A[Upload PDF Documents] --> B[Document Classification]
    B --> C[Text Extraction]
    C --> D[Contract Extraction Agent]
    D --> E[Financial Analysis Agent]
    D --> F[Risk Detection Agent]
    E --> G[Verification Agent]
    F --> G
    G --> H{Evidence sufficient?}
    H -->|Yes| I[Generate Report]
    H -->|No| J[Human Review]
    J --> G
    I --> K[Dashboard]
    I --> L[RAG Chat Assistant]
```

Key design choices ([ADRs](docs/adr/)):
1. **Deterministic first, hybrid extraction.** A German/English rule extractor and the LLM
   (Pydantic structured output) both return `{value, page, quote}`; a value survives only if its
   quote is on the cited page and the value is derivable from the quote. Agreement gives confidence
   1.0, disagreement becomes a conflict for review. Missing information stays `null`.
2. **Calculations are Python tools with `Decimal`**: `calculate_monthly_rent`, `calculate_annual_rent`,
   `calculate_rent_per_sqm`, `compare_service_charges`, `detect_overpayments`,
   `calculate_notice_deadline`, plus `search_contract_clauses` and `retrieve_document_evidence`.
3. **Amendments supersede by effective date**; every invoice is checked against the terms in force
   for its own billing month.
4. **Human in the loop** via LangGraph `interrupt()` with a Postgres checkpointer; a review decision
   resumes the run (loops back to verification, then report).
5. **Guardrails:** prompt-injection screening and removal, untrusted-data delimiters, redaction of
   bank/contact/tax data before LLM calls and in logs, number guard on generated text, chat answers
   without valid citations are withheld, tenant isolation (server-side sessions or an API key per tenant, 404 across tenants),
   bounded retries, daily LLM budget cap, token/cost/latency tracking per call.

## Run with Docker

The whole application is containerised: three services in `docker-compose.yml`.

| Service | Image | What it does |
|---|---|---|
| `db` | `pgvector/pgvector:pg16` | PostgreSQL with the pgvector extension (data in volume `pgdata`) |
| `backend` | `backend/Dockerfile` (Python 3.12, uv) | Runs `alembic upgrade head`, then FastAPI on :8000; uploads in volume `storage` |
| `frontend` | `frontend/Dockerfile` (Node build, nginx) | Serves the React app and proxies `/api`, `/docs`, `/health` to the backend |

```bash
git clone https://github.com/huxaiphaer/leaselense-ai.git && cd leaselense-ai
cp .env.example .env          # optional: set OPENAI_API_KEY (or leave empty for deterministic mode)
docker compose up -d --build
```
* App: http://localhost:8080, sign in with `demo@leaselens.local` / `leaselens-demo` (local defaults, set
  `DEMO_USER_*` in `.env` to change them), then click **Load demo data**
* API + Swagger: http://localhost:8000/docs (also via http://localhost:8080/docs)
* Ports taken? `FRONTEND_PORT=18080 BACKEND_PORT=18000 docker compose up -d --build`
* Reset everything: `docker compose down -v`

Without an API key everything runs deterministically (rules + hashing embeddings, zero cost). With a
key, the LLM extracts in parallel to the rules, writes the executive summary and answers chat
questions. Any OpenAI-compatible endpoint works (`OPENAI_BASE_URL`, `LLM_MODEL`). The live demo uses
OpenRouter: `openai/gpt-6-luna` for extraction, summaries and chat, `openai/text-embedding-3-small`
for pgvector embeddings, with `LLM_DAILY_BUDGET_USD=1.00` as a hard daily cap.

### Development
```bash
docker compose up -d db                         # Postgres + pgvector on :5432
cd backend && uv sync
export DATABASE_URL=postgresql+psycopg://leaselens:leaselens@localhost:5432/leaselens
uv run alembic upgrade head && uv run uvicorn app.main:app --reload
cd ../frontend && npm ci && npm run dev         # http://localhost:5173
```

### Tests, lint, evaluation
```bash
cd backend
export TEST_DATABASE_URL=postgresql+psycopg://leaselens:leaselens@localhost:5432/leaselens_test
uv run ruff check . && uv run pytest -q         # unit, integration, API, workflow, guardrails
LLM_MODE=off uv run python eval/run_eval.py     # writes eval/results/*.json|md
cd ../frontend && npm run lint && npm test && npm run build
```

End-to-end (Playwright, real browser against the full Docker stack; it resets the demo account's data):
```bash
docker compose up -d --build --wait
cd frontend && npx playwright install chromium && npm run test:e2e
```

| Suite | What it proves |
|---|---|
| Backend (Pytest, real PostgreSQL) | money and deadline maths, extraction, evidence checks, review workflow, sign-in, tenant isolation, prompt-injection guardrails |
| Frontend (Vitest) | sign-in gate, citations, evidence navigation, quote highlighting, formatting |
| End-to-end (Playwright) | three PDFs in, the €100 overpayment out, with the highlighted source and a cited answer |
| AI evaluation (`backend/eval`) | extraction and detection quality on a labelled dataset |

All of them run in GitHub Actions on every push.

## API
| Method | Path | |
|---|---|---|
| POST | /api/v1/auth/login, /api/v1/auth/logout | start / revoke a session (HttpOnly cookie) |
| GET | /api/v1/auth/me | the signed-in user |
| POST | /api/v1/documents/upload | multipart `file`, optional `contract_id`, `analyze` |
| POST | /api/v1/documents/{id}/analyze | runs the LangGraph workflow (202, background; `?sync=true` waits) |
| GET | /api/v1/documents, /api/v1/documents/{id} | status, progress, extracted fields with evidence |
| GET | /api/v1/documents/{id}/file, /pages/{n} | original PDF, page text |
| GET | /api/v1/contracts, /api/v1/contracts/{id} | contracts, terms timeline, financials, report |
| GET | /api/v1/contracts/{id}/risks | findings (risks, deadlines, conflicts, overpayments) |
| GET | /api/v1/contracts/{id}/financial-analysis | expected vs charged per invoice |
| GET | /api/v1/contracts/{id}/report | executive summary, facts, recommendations |
| POST | /api/v1/contracts/{id}/chat | RAG assistant with citations |
| POST | /api/v1/findings/{id}/review | approve / reject (resumes the paused workflow) |
| GET | /api/v1/dashboard | portfolio KPIs, deadlines, discrepancy chart, AI usage |
| POST | /api/v1/demo/load, /api/v1/demo/reset | demo helpers |
| GET | /health | liveness + mode |

All data routes need a session cookie (web app) or an `X-API-Key` header (scripts), see
[ADR 0006](docs/adr/0006-session-cookie-authentication.md).

## Documentation
* [AGENTS.md](AGENTS.md): development rules for humans and coding agents
* [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): system, workflow, data model, extraction diagrams
* [docs/EVALUATION.md](docs/EVALUATION.md): measured AI evaluation (both modes)
* [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md): plan, progress, issues fixed, next steps
* [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md): 15-minute interview walkthrough
* [docs/adr/](docs/adr/): architectural decision records

## Project layout
```
backend/   Alembic, tests, eval and the FastAPI app, structured as MVC:
  app/models/       Model: database tables only
  app/views/        View: one FastAPI router per resource (HTTP in, controller result out)
  app/controllers/  Controller: tenant-scoped queries, calculations, response building
  app/schemas.py    request and response shapes shared by views and controllers
  app/services/     use cases: analysis, ingest, LLM client
  app/agents/       LangGraph workflow; app/tools/ deterministic maths and search
frontend/  React + Vite + Tailwind + shadcn/ui
sample_documents/berlin-coffee/  the three demo PDFs
docs/      architecture, ADRs, evaluation, demo guide, screenshots
```
