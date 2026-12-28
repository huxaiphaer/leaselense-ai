"""Demo helpers: load the fictional Berlin Coffee GmbH documents, or wipe the tenant's data."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Tenant
from app.security import get_tenant
from app.services.demo import load_demo_documents, reset_tenant
from app.views.documents import demo_loaded

router = APIRouter(prefix="/api/v1/demo", tags=["demo"])


@router.post("/load", summary="Upload and analyse the three Berlin Coffee GmbH demo documents")
def load_demo(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    docs = load_demo_documents(db, tenant.id)
    if not docs:
        raise HTTPException(500, "Demo documents are missing from the image")
    return demo_loaded(docs)


@router.post("/reset", summary="Delete all documents, contracts and findings of this tenant")
def reset(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    reset_tenant(db, tenant.id)
    return {"ok": True}
