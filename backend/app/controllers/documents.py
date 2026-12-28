import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.controllers.dependencies import own_contract, own_document
from app.db import get_db
from app.models import Document, Tenant, queries
from app.security import get_tenant
from app.services import analysis
from app.services.ingest import UploadError, store_document
from app.services.pdf import PdfError
from app.tools.search import retrieve_document_evidence
from app.views import documents as views
from app.views.schemas import AnalyzeResponse, DocumentDetail, DocumentOut

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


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
        own_contract(contract_id, tenant, db)
    data = await file.read(get_settings().max_upload_mb * 1024 * 1024 + 1)
    try:
        doc = store_document(db, tenant.id, file.filename or "document.pdf", data, contract_id)
    except (UploadError, PdfError) as exc:
        raise HTTPException(422, str(exc)) from exc
    if analyze and doc.status == "uploaded":
        analysis.mark_queued(db, doc)
        background.add_task(analysis.analyze_in_background, doc.id)
    return doc


@router.get("", response_model=list[DocumentOut])
def list_documents(
    contract_id: uuid.UUID | None = None, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)
):
    return queries.list_documents(db, tenant.id, contract_id)


@router.get("/{doc_id}", response_model=DocumentDetail)
def get_document(doc: Document = Depends(own_document), db: Session = Depends(get_db)):
    return views.document_detail(doc, queries.latest_run(db, doc))


@router.get("/{doc_id}/file", response_class=FileResponse, summary="Original PDF")
def get_file(doc: Document = Depends(own_document)):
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
    evidence = retrieve_document_evidence(db, tenant.id, doc_id, page)
    if evidence is None:
        raise HTTPException(404, "Page not found")
    return evidence


@router.post(
    "/{doc_id}/analyze",
    response_model=AnalyzeResponse,
    status_code=202,
    summary="Run the LangGraph analysis workflow on a document",
)
def analyze(
    background: BackgroundTasks,
    doc: Document = Depends(own_document),
    sync: bool = Query(False, description="Wait for the result (used by tests and scripts)"),
    db: Session = Depends(get_db),
):
    if doc.status in ("processing", "queued"):
        return views.analysis_status(doc, "Analysis already running")
    if doc.status == "ocr_required" and not any(p.char_count >= 40 for p in doc.pages):
        return views.analysis_status(doc)
    if sync:
        run = analysis.analyze_now(db, doc)
        return views.analysis_status(doc, run=run)
    analysis.mark_queued(db, doc)
    background.add_task(analysis.analyze_in_background, doc.id)
    return views.analysis_status(doc, "Analysis started")


@router.delete("/{doc_id}", status_code=204)
def delete_document(doc: Document = Depends(own_document), db: Session = Depends(get_db)):
    analysis.remove_document(db, doc)
