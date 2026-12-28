"""API response/request models (Pydantic v2)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Evidence(BaseModel):
    document_id: str | None = None
    document: str | None = None
    doc_type: str | None = None
    field: str | None = None
    page: int | None = None
    quote: str | None = None
    verified: bool | None = None


class ExtractedField(BaseModel):
    """One extracted value with its provenance. value is null whenever it is not verified."""

    label: str
    kind: str
    value: str | int | float | None
    source_document_id: str | None = None
    source_document: str | None = None
    page: int | None = None
    quote: str | None = None
    validation_status: Literal["verified", "not_found", "unsupported", "invalid", "conflict"]
    reason: str | None = None
    rejected_value: str | None = None
    confidence: float = 0
    method: str | None = None
    alternatives: list[dict] = Field(default_factory=list)


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    contract_id: uuid.UUID | None
    filename: str
    doc_type: str | None
    doc_type_confidence: float | None
    language: str | None
    page_count: int
    size_bytes: int
    ocr_required: bool
    status: str
    progress: int
    progress_message: str | None
    error: str | None
    security_flags: list[dict]
    created_at: datetime
    analyzed_at: datetime | None


class DocumentDetail(DocumentOut):
    fields: dict[str, ExtractedField] = Field(default_factory=dict)
    extraction_method: str | None = None
    last_run: dict | None = None


class FindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    contract_id: uuid.UUID | None
    document_id: uuid.UUID | None
    kind: str
    severity: str
    basis: Literal["contractual_fact", "calculation", "ai_interpretation"]
    title: str
    description: str
    amount: Decimal | None
    annual_impact: Decimal | None
    due_date: str | None
    confidence: float
    evidence: list[Evidence]
    requires_review: bool
    status: str
    review_note: str | None
    reviewed_at: datetime | None


class ContractSummary(BaseModel):
    id: uuid.UUID
    title: str
    reference: str | None
    tenant_name: str | None
    landlord_name: str | None
    property_address: str | None
    review_status: str
    document_count: int
    monthly_total: str | None
    potential_monthly_overpayment: str | None
    open_risks: int
    updated_at: datetime


class ContractDetail(ContractSummary):
    terms: dict
    financial: dict
    report: dict
    documents: list[DocumentOut]
    fields: dict[str, ExtractedField]


class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


class Citation(BaseModel):
    id: str
    document_id: str | None
    document: str
    page: int | None
    quote: str
    kind: str
    doc_type: str | None = None
    score: float | None = None


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation]
    insufficient_evidence: bool
    basis: str
    mode: Literal["llm", "deterministic"]
    disclaimer: str
    usage: dict
    retrieval: dict = {}


class ReviewRequest(BaseModel):
    decision: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=2000)


class AnalyzeResponse(BaseModel):
    document_id: uuid.UUID
    status: str
    run_id: uuid.UUID | None = None
    message: str


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    email: str
    name: str
    organisation: str
