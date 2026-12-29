"""Path parameters -> the signed-in tenant's row (or 404, via the controller's NotFound)."""

import uuid

from fastapi import Depends
from sqlalchemy.orm import Session

from app.controllers import contracts, documents
from app.db import get_db
from app.models import Contract, Document, Finding, Tenant
from app.security import get_tenant


def own_document(
    doc_id: uuid.UUID, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)
) -> Document:
    return documents.get_document(db, tenant.id, doc_id)


def own_contract(
    contract_id: uuid.UUID, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)
) -> Contract:
    return contracts.get_contract(db, tenant.id, contract_id)


def own_finding(
    finding_id: uuid.UUID, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)
) -> Finding:
    return contracts.get_finding(db, tenant.id, finding_id)
