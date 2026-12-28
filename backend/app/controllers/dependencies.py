"""Load a resource of the signed-in tenant, or answer 404.

"Missing" and "belongs to another tenant" get the same answer, so nobody can probe for ids.
"""

import uuid

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Contract, Document, Finding, Tenant, queries
from app.security import get_tenant


def own_document(
    doc_id: uuid.UUID, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)
) -> Document:
    if (doc := queries.find_document(db, tenant.id, doc_id)) is None:
        raise HTTPException(404, "Document not found")
    return doc


def own_contract(
    contract_id: uuid.UUID, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)
) -> Contract:
    if (contract := queries.find_contract(db, tenant.id, contract_id)) is None:
        raise HTTPException(404, "Contract not found")
    return contract


def own_finding(
    finding_id: uuid.UUID, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)
) -> Finding:
    if (finding := queries.find_finding(db, tenant.id, finding_id)) is None:
        raise HTTPException(404, "Finding not found")
    return finding
