import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.controllers import documents as controller
from app.db import get_db
from app.models import Document, Tenant
from app.schemas import AnalyzeResponse, DocumentDetail, DocumentOut
from app.security import get_tenant
from app.views.dependencies import own_document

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
    controller.check_upload_target(db, tenant.id, contract_id)  # 404 before reading the body
    data = await file.read(get_settings().max_upload_mb * 1024 * 1024 + 1)
    return controller.upload(
        db,
        tenant.id,
        file.filename or "document.pdf",
        data,
        contract_id,
        analyze=analyze,
        schedule=background.add_task,
    )


@router.get("", response_model=list[DocumentOut])
def list_documents(
    contract_id: uuid.UUID | None = None, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)
):
    return controller.list_documents(db, tenant.id, contract_id)


@router.get("/{doc_id}", response_model=DocumentDetail)
def get_document(doc: Document = Depends(own_document), db: Session = Depends(get_db)):
    return controller.document_detail(db, doc)


@router.get("/{doc_id}/file", response_class=FileResponse, summary="Original PDF")
def get_file(doc: Document = Depends(own_document)):
    return FileResponse(
        controller.stored_file(doc),
        media_type="application/pdf",
        filename=doc.filename,
        content_disposition_type="inline",
    )


@router.get("/{doc_id}/pages/{page}", summary="Text of one page (evidence lookup)")
def get_page(
    doc_id: uuid.UUID, page: int, tenant: Tenant = Depends(get_tenant), db: Session = Depends(get_db)
):
    return controller.page_evidence(db, tenant.id, doc_id, page)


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
    return controller.analyze(db, doc, sync=sync, schedule=background.add_task)


@router.delete("/{doc_id}", status_code=204)
def delete_document(doc: Document = Depends(own_document), db: Session = Depends(get_db)):
    controller.delete_document(db, doc)
