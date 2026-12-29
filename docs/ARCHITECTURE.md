# Architecture

## System overview

```mermaid
flowchart LR
    U[User browser] -->|HTTPS| FE[Frontend<br/>React + Vite + Tailwind + shadcn/ui<br/>nginx]
    FE -->|/api same-origin proxy| API[FastAPI backend<br/>Pydantic v2]
    API --> WF[LangGraph workflow<br/>per document]
    API --> CHAT[RAG assistant]
    WF --> TOOLS[Deterministic tools<br/>Decimal finance, dates, search]
    WF -->|structured outputs| LLM[(OpenAI-compatible LLM<br/>optional)]
    CHAT --> LLM
    WF --> DB[(PostgreSQL 16<br/>+ pgvector)]
    CHAT --> DB
    API --> FS[(PDF storage<br/>per tenant)]
    WF -.->|optional| LS[LangSmith tracing]
```

## Code structure: MVC

```mermaid
flowchart LR
    R[React UI] -->|HTTP| V[Views<br/>app/views: routers]
    V --> C[Controllers<br/>app/controllers: queries + logic]
    C --> M[Models<br/>app/models: tables]
    C --> S[Services, agents, tools]
    S --> M
    C -->|schemas.py| V
    V -->|JSON| R
```

* **Model** (`app/models/`): SQLAlchemy tables only. No queries.
* **View** (`app/views/`): one FastAPI router per resource. A route reads the request, calls one
  controller function and returns its result: no SQL, no loops or branches. `errors.py` turns
  controller errors (`NotFound`, `InvalidInput`, ...) into status codes; `dependencies.py` loads the
  tenant's row for a path id. React renders the responses for people.
* **Controller** (`app/controllers/`): all the logic behind an endpoint: the tenant-scoped queries,
  the calculations (portfolio totals, deadlines, risk order) and building the response from
  `app/schemas.py`. It never imports FastAPI, so it is tested without HTTP (`tests/test_controllers.py`).
* Long-running use cases stay below the controllers in `services/`, `agents/`, `tools/` and `assistant/`.

`tests/test_architecture.py` fails the build when a layer imports one it must not know about, a
model runs a query, or a route grows logic.
See [ADR 0007](adr/0007-mvc-structure.md).

## Product flow and LangGraph workflow

The product flow (from the brief):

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

How it is implemented in `backend/app/agents/graph.py` (node names are the real ones):

```mermaid
flowchart TD
    S((start)) --> CL[document_classification<br/>keyword scoring, LLM only if unsure]
    CL --> TX[text_extraction<br/>scan detection, injection screen, chunk + embed to pgvector]
    TX -->|no text layer| OCR[ocr_required]
    TX -->|unknown type| UNS[unsupported]
    TX --> CE[contract_extraction<br/>rules + LLM structured output<br/>quote/page verification, self-consistency]
    CE -->|critical field unsupported<br/>and attempts < MAX| CE
    CE -->|no matching contract| FIN[finalize]
    CE -->|fan-out| FA[financial_analysis<br/>supersession timeline, Decimal tools]
    CE -->|fan-out| RD[risk_detection<br/>deadlines, index, renewal, maintenance]
    FA --> VE[verification<br/>re-check every quote, conflicts,<br/>missing evidence, injection flags]
    RD --> VE
    VE -->|evidence sufficient| RP[report<br/>template facts, LLM summary with number guard]
    VE -->|pending review| HR[human_review<br/>interrupt, checkpointed in Postgres]
    HR -->|POST /findings/id/review resumes| VE
    RP --> FIN
    FIN --> E((end))
    OCR --> E
    UNS --> E
    X[any node error] -.-> FAIL[fail: document marked failed with message] -.-> E
```

* State holds only JSON-safe data; nodes open their own DB sessions (the two parallel branches run
  in threads). The Postgres checkpointer (`langgraph-checkpoint-postgres`) persists runs that pause
  at `human_review`, so a review can resume them after a restart.
* Bounded retries: `LLM_MAX_RETRIES` per structured call (invalid output is fed back), and
  `MAX_EXTRACTION_ATTEMPTS` for extraction re-runs with verification feedback.
* Verified figures (terms, financial analysis) are published at verification so the dashboard is
  current; the report is written only once the evidence gate passes.

## Data model

```mermaid
erDiagram
    TENANT ||--o{ CONTRACT : owns
    TENANT ||--o{ DOCUMENT : owns
    CONTRACT ||--o{ DOCUMENT : groups
    DOCUMENT ||--o{ DOCUMENT_PAGE : has
    DOCUMENT ||--o{ CHUNK : "embedded (vector 1536)"
    CONTRACT ||--o{ FINDING : has
    DOCUMENT ||--o{ ANALYSIS_RUN : traced
    DOCUMENT ||--o{ LLM_CALL : costs
```

## Extraction and verification

```mermaid
sequenceDiagram
    participant R as Rules extractor
    participant L as LLM (structured output)
    participant V as verify_field
    participant M as merge
    R->>V: value, page, quote
    L->>V: value, page, quote
    V->>V: quote on cited page? (else search other pages)
    V->>V: value derivable from quote? (amounts, dates, months parsed)
    V->>M: verified / unsupported / not_found
    M->>M: both verified + agree -> confidence 1.0
    M->>M: both verified + disagree -> conflict, value null, review
    M->>M: one verified -> that one (0.85 / 0.8)
```

## Vector search (pgvector)

* **Store:** table `chunks` in PostgreSQL, column `embedding vector(1536)`, HNSW index with
  `vector_cosine_ops` (migration `0001`). One chunk per clause (`§` heading), never across page
  boundaries, so every hit carries an exact page number.
* **Embeddings:** OpenRouter `openai/text-embedding-3-small` in production; a deterministic hashing
  embedder offline (tests, CI, no key).
* **Query** (`app/tools/search.py::search_contract_clauses`): cosine distance via pgvector, filtered by
  tenant and contract, with a small keyword bonus for exact German terms. HNSW filters after its graph
  walk, so with many tenants a filtered query could return too few rows; the query therefore enables
  `hnsw.iterative_scan = relaxed_order` and `ef_search = 100` (pgvector 0.8+).
* **Use:** the assistant answers from the top passages (scores are returned to the UI under "Vector
  search") plus the verified facts; passages below `MIN_RETRIEVAL_SCORE` are ignored, and instruction-like
  passages are neutralised before they reach the model.
