"""Risks, deadlines, conflicts and overpayments, with evidence and review state."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.base import JSONType, new_id, now


class Finding(Base):
    __tablename__ = "findings"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    contract_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contracts.id", ondelete="CASCADE"), index=True
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    fingerprint: Mapped[str] = mapped_column(String(40), index=True)
    kind: Mapped[str] = mapped_column(String(40))  # overpayment|risk|deadline|conflict|...
    severity: Mapped[str] = mapped_column(String(10))  # low|medium|high
    basis: Mapped[str] = mapped_column(String(20))  # contractual_fact|ai_interpretation|calculation
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    annual_impact: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    due_date: Mapped[str | None] = mapped_column(String(10))
    confidence: Mapped[float] = mapped_column(default=1.0)
    evidence: Mapped[list] = mapped_column(JSONType, default=list)
    data: Mapped[dict] = mapped_column(JSONType, default=dict)
    requires_review: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open|pending_review|approved|rejected
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
