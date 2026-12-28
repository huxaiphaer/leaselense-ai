"""Demo helpers: load the fictional Berlin Coffee GmbH documents, or wipe the tenant's data."""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.agents.graph import run_document_analysis
from app.db import get_db
from app.models import AnalysisRun, Chunk, Contract, Document, Finding, LLMCall, Tenant
from app.security import get_tenant
from app.services.ingest import store_document

router = APIRouter(prefix="/api/v1/demo", tags=["demo"])
DEMO_DIR = Path(__file__).resolve().parents[2] / "demo_documents"


@router.post("/load", summary="Upload and analyse the three Berlin Coffee GmbH demo documents")
def load_demo(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    files = sorted(DEMO_DIR.glob("*.pdf"))
    if not files:
        raise HTTPException(500, "Demo documents are missing from the image")
    results = []
    for path in files:  # order matters: lease, amendment, invoice
        doc = store_document(db, tenant.id, path.name, path.read_bytes())
        if doc.status not in ("analyzed", "needs_review"):
            run_document_analysis(db, str(doc.id))
        db.refresh(doc)
        results.append(
            {
                "document_id": str(doc.id),
                "filename": doc.filename,
                "status": doc.status,
                "doc_type": doc.doc_type,
            }
        )
    return {"documents": results}


@router.post("/reset", summary="Delete all documents, contracts and findings of this tenant")
def reset(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    for doc in db.scalars(select(Document).where(Document.tenant_id == tenant.id)):
        Path(doc.storage_path).unlink(missing_ok=True)
    for model in (Finding, Chunk, LLMCall, AnalysisRun, Document, Contract):
        db.execute(delete(model).where(model.tenant_id == tenant.id))
    db.commit()
    return {"ok": True}
