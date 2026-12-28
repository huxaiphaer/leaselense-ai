import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Contract, Document, Finding, Tenant


def own_document(db: Session, tenant: Tenant, doc_id: uuid.UUID) -> Document:
    doc = db.scalar(select(Document).where(Document.id == doc_id, Document.tenant_id == tenant.id))
    if doc is None:  # same answer for "missing" and "other tenant's": no existence leak
        raise HTTPException(404, "Document not found")
    return doc


def own_contract(db: Session, tenant: Tenant, contract_id: uuid.UUID) -> Contract:
    c = db.scalar(select(Contract).where(Contract.id == contract_id, Contract.tenant_id == tenant.id))
    if c is None:
        raise HTTPException(404, "Contract not found")
    return c


def own_finding(db: Session, tenant: Tenant, finding_id: uuid.UUID) -> Finding:
    f = db.scalar(select(Finding).where(Finding.id == finding_id, Finding.tenant_id == tenant.id))
    if f is None:
        raise HTTPException(404, "Finding not found")
    return f
