"""Demo data: the fictional Berlin Coffee GmbH documents, and wiping a tenant's data."""

import uuid
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.controllers.documents import list_documents
from app.controllers.errors import Unavailable
from app.models import AnalysisRun, Chunk, Contract, Document, Finding, LLMCall
from app.services.analysis import analyze_now
from app.services.ingest import store_document

DEMO_DIR = Path(__file__).resolve().parents[2] / "demo_documents"


def load_demo_documents(db: Session, tenant_id: uuid.UUID) -> list[Document]:
    docs = []
    for path in sorted(DEMO_DIR.glob("*.pdf")):  # order matters: lease, amendment, invoice
        doc = store_document(db, tenant_id, path.name, path.read_bytes())
        if doc.status not in ("analyzed", "needs_review"):
            analyze_now(db, doc)
        docs.append(doc)
    return docs


def load(db: Session, tenant_id: uuid.UUID) -> dict:
    docs = load_demo_documents(db, tenant_id)
    if not docs:
        raise Unavailable("Demo documents are missing from the image")
    return {
        "documents": [
            {"document_id": str(d.id), "filename": d.filename, "status": d.status, "doc_type": d.doc_type}
            for d in docs
        ]
    }


def delete_tenant_data(db: Session, tenant_id: uuid.UUID) -> None:
    for model in (Finding, Chunk, LLMCall, AnalysisRun, Document, Contract):
        db.execute(delete(model).where(model.tenant_id == tenant_id))
    db.commit()


def reset(db: Session, tenant_id: uuid.UUID) -> dict:
    for doc in list_documents(db, tenant_id):
        Path(doc.storage_path).unlink(missing_ok=True)
    delete_tenant_data(db, tenant_id)
    return {"ok": True}
