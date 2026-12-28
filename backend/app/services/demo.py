"""The fictional Berlin Coffee GmbH documents, and wiping a tenant's data."""

import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.models import Document, queries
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


def reset_tenant(db: Session, tenant_id: uuid.UUID) -> None:
    for doc in queries.list_documents(db, tenant_id):
        Path(doc.storage_path).unlink(missing_ok=True)
    queries.delete_tenant_data(db, tenant_id)
