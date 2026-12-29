"""Demo helpers: load the fictional Berlin Coffee GmbH documents, or wipe the tenant's data."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.controllers import demo
from app.db import get_db
from app.models import Tenant
from app.security import get_tenant

router = APIRouter(prefix="/api/v1/demo", tags=["demo"])


@router.post("/load", summary="Upload and analyse the three Berlin Coffee GmbH demo documents")
def load_demo(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    return demo.load(db, tenant.id)


@router.post("/reset", summary="Delete all documents, contracts and findings of this tenant")
def reset(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    return demo.reset(db, tenant.id)
