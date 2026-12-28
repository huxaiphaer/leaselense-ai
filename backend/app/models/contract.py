"""A lease with its effective terms, figures and report."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.base import JSONType, new_id, now

if TYPE_CHECKING:
    from app.models.document import Document


class Contract(Base):
    __tablename__ = "contracts"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    reference: Mapped[str | None] = mapped_column(String(120), index=True)
    title: Mapped[str] = mapped_column(String(300))
    tenant_name: Mapped[str | None] = mapped_column(String(300))
    landlord_name: Mapped[str | None] = mapped_column(String(300))
    property_address: Mapped[str | None] = mapped_column(String(500))
    terms: Mapped[dict] = mapped_column(JSONType, default=dict)  # effective terms + evidence
    financial: Mapped[dict] = mapped_column(JSONType, default=dict)
    report: Mapped[dict] = mapped_column(JSONType, default=dict)
    review_status: Mapped[str] = mapped_column(String(30), default="clear")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    documents: Mapped[list["Document"]] = relationship(back_populates="contract")
