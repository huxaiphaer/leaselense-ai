# ADR 0003: One PostgreSQL with pgvector; tenant isolation by API key

Status: accepted

## Decision
Relational data, vectors (HNSW cosine index) and LangGraph checkpoints live in one PostgreSQL 16
with pgvector. Each tenant has an API key (stored as SHA-256); every query filters `tenant_id` and
cross-tenant access returns 404. Files are stored under a per-tenant directory with generated names.

## Consequences
Simple to run (one service), transactional consistency between findings and vectors. For production:
replace API keys with OIDC/JWT and add Postgres row-level security as a second line of defence.
Embeddings: OpenAI-compatible model when a key exists, otherwise a deterministic hashing embedder
(lexical) so retrieval still works offline; the evaluation report states which one ran.
