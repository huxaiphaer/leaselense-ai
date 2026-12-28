import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.graph import run_document_analysis
from app.api.deps import own_contract, own_document
from app.config import get_settings
from app.db import SessionLocal, get_db
from app.models import AnalysisRun, Document, Tenant
from app.schemas import AnalyzeResponse, DocumentDetail, DocumentOut
from app.security import get_tenant
from app.services.ingest import UploadError, store_document
from app.services.pdf import PdfError
from app.tools.search import retrieve_document_evidence

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])
log = logging.getLogger(__name__)


@router.post(
    "/upload",
    response_model=DocumentOut,
    status_code=201,
    summary="Upload a lease, amendment, invoice, statement or adjustment letter (PDF)",
)
async def upload(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    contract_id: uuid.UUID | None = Form(default=None),
    analyze: bool = Form(default=False, description="Start analysis right after upload"),
    tenant: Tenant = Depends(get_tenant),
    db: Session = Depends(get_db),
):
    if contract_id:
        own_contract(db, tenant, contract_id)
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    try:
        doc = store_document(db, tenant.id, file.filename or "document.pdf", data, contract_id)
    except (UploadError, PdfError) as exc:
        raise HTTPException(422, str(exc)) from exc
    if analyze and doc.status == "uploaded":
        doc.status, doc.progress, doc.progress_message = "queued", 2, "Queued for analysis…"
        db.commit()
        background.add_task(_analyze_bg, doc.id)
    return doc


@router.get("", response_model=list[DocumentOut])
def list_documents(
    contract_id: uuid.UUID | None = None, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)
):
    stmt = select(Document).where(Document.tenant_id == tenant.id).order_by(Document.created_at.desc())
    if contract_id:
        stmt = stmt.where(Document.contract_id == contract_id)
    return db.scalars(stmt).all()


@router.get("/{doc_id}", response_model=DocumentDetail)
def get_document(doc_id: uuid.UUID, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    doc = own_document(db, tenant, doc_id)
    run = db.scalar(
        select(AnalysisRun)
        .where(AnalysisRun.document_id == doc.id)
        .order_by(AnalysisRun.started_at.desc())
        .limit(1)
    )
    last_run = None
    if run:
        last_run = {
            "id": str(run.id),
            "status": run.status,
            "trace": run.trace,
            "latency_ms": run.latency_ms,
            "error": run.error,
        }
    return DocumentDetail(
        **DocumentOut.model_validate(doc).model_dump(),
        fields=(doc.extraction or {}).get("fields", {}),
        extraction_method=(doc.extraction or {}).get("method"),
        last_run=last_run,
    )


@router.get("/{doc_id}/file", response_class=FileResponse, summary="Original PDF")
def get_file(doc_id: uuid.UUID, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    doc = own_document(db, tenant, doc_id)
    path = Path(doc.storage_path)
    if not path.is_file():
        raise HTTPException(410, "The stored file is no longer available")
    return FileResponse(
        path, media_type="application/pdf", filename=doc.filename, content_disposition_type="inline"
    )


@router.get("/{doc_id}/pages/{page}", summary="Text of one page (evidence lookup)")
def get_page(
    doc_id: uuid.UUID, page: int, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)
):
    ev = retrieve_document_evidence(db, tenant.id, doc_id, page)
    if ev is None:
        raise HTTPException(404, "Page not found")
    return ev


@router.post(
    "/{doc_id}/analyze",
    response_model=AnalyzeResponse,
    status_code=202,
    summary="Run the LangGraph analysis workflow on a document",
)
def analyze(
    doc_id: uuid.UUID,
    background: BackgroundTasks,
    sync: bool = Query(False, description="Wait for the result (used by tests and scripts)"),
    tenant: Tenant = Depends(get_tenant),
    db: Session = Depends(get_db),
):
    doc = own_document(db, tenant, doc_id)
    if doc.status in ("processing", "queued"):
        return AnalyzeResponse(document_id=doc.id, status=doc.status, message="Analysis already running")
    if doc.status == "ocr_required" and not any(p.char_count >= 40 for p in doc.pages):
        return AnalyzeResponse(document_id=doc.id, status="ocr_required", message=doc.progress_message or "")
    if sync:
        run = run_document_analysis(db, str(doc.id))
        db.refresh(doc)
        return AnalyzeResponse(
            document_id=doc.id, status=doc.status, run_id=run.id, message=doc.progress_message or ""
        )
    doc.status, doc.progress, doc.progress_message = "queued", 2, "Queued for analysis…"
    db.commit()
    background.add_task(_analyze_bg, doc.id)
    return AnalyzeResponse(document_id=doc.id, status="queued", message="Analysis started")


@router.delete("/{doc_id}", status_code=204)
def delete_document(doc_id: uuid.UUID, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)):
    doc = own_document(db, tenant, doc_id)
    contract_id = doc.contract_id
    Path(doc.storage_path).unlink(missing_ok=True)
    db.delete(doc)
    db.commit()
    if contract_id:
        # terms, figures, findings and the report must no longer rely on the deleted document
        from datetime import date

        from app.agents.graph import analyze_contract
        from app.services.llm import UsageLog

        analyze_contract(db, str(contract_id), UsageLog(), date.today())


def _analyze_bg(doc_id: uuid.UUID) -> None:
    db = SessionLocal()
    try:
        run_document_analysis(db, str(doc_id))
    except Exception:  # noqa: BLE001 - never crash the worker; mark the document failed
        log.exception("background analysis failed")
        db.rollback()
        doc = db.get(Document, doc_id)
        if doc:
            doc.status, doc.progress = "failed", 100
            doc.progress_message = "Analysis failed unexpectedly. Please try again."
            db.commit()
    finally:
        db.close()
