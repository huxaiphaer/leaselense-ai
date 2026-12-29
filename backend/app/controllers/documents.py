"""Documents: upload, list, detail, analysis and deletion."""

import uuid
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.controllers.contracts import get_contract
from app.controllers.errors import Gone, InvalidInput, NotFound
from app.models import AnalysisRun, Document
from app.schemas import AnalyzeResponse, DocumentDetail, DocumentOut
from app.services import analysis
from app.services.ingest import UploadError, store_document
from app.services.pdf import PdfError
from app.tools.search import retrieve_document_evidence

Schedule = Callable[..., None]  # e.g. FastAPI's BackgroundTasks.add_task


def get_document(db: Session, tenant_id: uuid.UUID, doc_id: uuid.UUID) -> Document:
    doc = db.scalar(select(Document).where(Document.id == doc_id, Document.tenant_id == tenant_id))
    if doc is None:
        raise NotFound("Document")
    return doc


def list_documents(db: Session, tenant_id: uuid.UUID, contract_id: uuid.UUID | None = None) -> list[Document]:
    stmt = select(Document).where(Document.tenant_id == tenant_id).order_by(Document.created_at.desc())
    if contract_id:
        stmt = stmt.where(Document.contract_id == contract_id)
    return list(db.scalars(stmt))


def latest_run(db: Session, doc: Document) -> AnalysisRun | None:
    return db.scalar(
        select(AnalysisRun)
        .where(AnalysisRun.document_id == doc.id)
        .order_by(AnalysisRun.started_at.desc())
        .limit(1)
    )


def document_detail(db: Session, doc: Document) -> DocumentDetail:
    run = latest_run(db, doc)
    extraction = doc.extraction or {}
    return DocumentDetail(
        **DocumentOut.model_validate(doc).model_dump(),
        fields=extraction.get("fields", {}),
        extraction_method=extraction.get("method"),
        last_run=run
        and {
            "id": str(run.id),
            "status": run.status,
            "trace": run.trace,
            "latency_ms": run.latency_ms,
            "error": run.error,
        },
    )


def check_upload_target(db: Session, tenant_id: uuid.UUID, contract_id: uuid.UUID | None) -> None:
    if contract_id:
        get_contract(db, tenant_id, contract_id)


def upload(
    db: Session,
    tenant_id: uuid.UUID,
    filename: str,
    data: bytes,
    contract_id: uuid.UUID | None,
    *,
    analyze: bool,
    schedule: Schedule,
) -> Document:
    check_upload_target(db, tenant_id, contract_id)
    try:
        doc = store_document(db, tenant_id, filename, data, contract_id)
    except (UploadError, PdfError) as exc:
        raise InvalidInput(str(exc)) from exc
    if analyze and doc.status == "uploaded":
        analysis.mark_queued(db, doc)
        schedule(analysis.analyze_in_background, doc.id)
    return doc


def analysis_status(
    doc: Document, message: str | None = None, run: AnalysisRun | None = None
) -> AnalyzeResponse:
    return AnalyzeResponse(
        document_id=doc.id,
        status=doc.status,
        run_id=run.id if run else None,
        message=doc.progress_message or "" if message is None else message,
    )


def analyze(db: Session, doc: Document, *, sync: bool, schedule: Schedule) -> AnalyzeResponse:
    if doc.status in ("processing", "queued"):
        return analysis_status(doc, "Analysis already running")
    if doc.status == "ocr_required" and not any(p.char_count >= 40 for p in doc.pages):
        return analysis_status(doc)
    if sync:
        return analysis_status(doc, run=analysis.analyze_now(db, doc))
    analysis.mark_queued(db, doc)
    schedule(analysis.analyze_in_background, doc.id)
    return analysis_status(doc, "Analysis started")


def stored_file(doc: Document) -> Path:
    path = Path(doc.storage_path)
    if not path.is_file():
        raise Gone("The stored file is no longer available")
    return path


def page_evidence(db: Session, tenant_id: uuid.UUID, doc_id: uuid.UUID, page: int):
    evidence = retrieve_document_evidence(db, tenant_id, doc_id, page)
    if evidence is None:
        raise NotFound("Page")
    return evidence


def delete_document(db: Session, doc: Document) -> None:
    analysis.remove_document(db, doc)
