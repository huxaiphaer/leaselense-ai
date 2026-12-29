from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.controllers import dashboard as controller
from app.db import get_db
from app.models import Tenant
from app.security import get_tenant

router = APIRouter(prefix="/api/v1", tags=["dashboard"])


@router.get("/dashboard")
def dashboard(tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    return controller.dashboard(db, tenant.id, date.today())
