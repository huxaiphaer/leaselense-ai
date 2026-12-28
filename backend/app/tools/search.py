"""Retrieval tools over pgvector, always scoped to one tenant (and optionally one contract)."""

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import Chunk, Document, DocumentPage
from app.services.embeddings import embed_query


@dataclass
class ClauseHit:
    chunk_id: str
    document_id: str
    document: str
    doc_type: str | None
    page: int
    section: str | None
    text: str
    score: float
    suspicious: bool


def search_contract_clauses(
    db: Session, tenant_id: uuid.UUID, query: str, contract_id: uuid.UUID | None = None, k: int = 6
) -> list[ClauseHit]:
    """Semantic search (cosine) blended with a keyword bonus, so exact German terms like
    'Kündigungsfrist' still win when embeddings are lexical-only."""
    vec = embed_query(query)
    dist = Chunk.embedding.cosine_distance(vec)
    stmt = (
        select(Chunk, Document.filename, Document.doc_type, dist.label("dist"))
        .join(Document, Document.id == Chunk.document_id)
        .where(Chunk.tenant_id == tenant_id, Document.tenant_id == tenant_id)
    )
    if contract_id:
        stmt = stmt.where(Chunk.contract_id == contract_id)
    # HNSW filters *after* the graph walk: with many tenants the nearest neighbours may all belong
    # to someone else and this tenant gets too few rows. Iterative scans (pgvector >= 0.8) keep
    # walking until enough rows pass the tenant filter.
    db.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
    db.execute(text("SET LOCAL hnsw.ef_search = 100"))
    rows = db.execute(stmt.order_by(dist).limit(k * 3)).all()
    terms = {t for t in re.findall(r"[a-zäöüß]{4,}", query.lower())}
    hits = []
    for chunk, filename, doc_type, d in rows:
        text_l = chunk.text.lower()
        bonus = 0.05 * sum(1 for t in terms if t in text_l)
        hits.append(
            ClauseHit(
                str(chunk.id),
                str(chunk.document_id),
                filename,
                doc_type,
                chunk.page_number,
                chunk.section,
                chunk.text,
                round(1 - float(d) + bonus, 4),
                chunk.suspicious,
            )
        )
    hits.sort(key=lambda h: h.score, reverse=True)
    return hits[:k]


def retrieve_document_evidence(
    db: Session, tenant_id: uuid.UUID, document_id: uuid.UUID, page: int
) -> dict | None:
    """The full text of one cited page, for the evidence viewer and for re-verification."""
    row = db.execute(
        select(DocumentPage, Document.filename)
        .join(Document, Document.id == DocumentPage.document_id)
        .where(Document.tenant_id == tenant_id, Document.id == document_id, DocumentPage.page_number == page)
    ).first()
    if row is None:
        return None
    p, filename = row
    return {"document_id": str(document_id), "document": filename, "page": page, "text": p.text}
