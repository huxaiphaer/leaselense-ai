"""Upload pipeline: validate, store, extract pages, chunk and embed (before analysis)."""

import hashlib
import uuid
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Chunk, Document, DocumentPage
from app.security import neutralize, scan_for_injection
from app.services.chunking import chunk_pages
from app.services.embeddings import embed_texts
from app.services.pdf import extract_pdf


class UploadError(ValueError):
    pass


def store_document(
    db: Session, tenant_id: uuid.UUID, filename: str, data: bytes, contract_id: uuid.UUID | None = None
) -> Document:
    settings = get_settings()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise UploadError(f"File is larger than {settings.max_upload_mb} MB.")
    if not data.startswith(b"%PDF"):
        raise UploadError("Only PDF files are supported.")
    sha = hashlib.sha256(data).hexdigest()
    dup = db.scalar(select(Document).where(Document.tenant_id == tenant_id, Document.sha256 == sha))
    if dup is not None:
        return dup
    pdf = extract_pdf(data)  # raises PdfError with a user-facing message
    doc_id = uuid.uuid4()
    # tenant-scoped storage path; the original filename is never used as a path
    path = Path(settings.storage_dir) / str(tenant_id) / f"{doc_id}.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    safe_name = Path(filename or "document.pdf").name[:200]
    doc = Document(
        id=doc_id,
        tenant_id=tenant_id,
        contract_id=contract_id,
        filename=safe_name,
        storage_path=str(path),
        sha256=sha,
        size_bytes=len(data),
        language=pdf.language,
        page_count=len(pdf.pages),
        ocr_required=pdf.ocr_required,
        status="ocr_required" if pdf.empty else "uploaded",
        progress_message=(
            "Scanned document: OCR is required before analysis."
            if pdf.empty
            else "Uploaded. Ready for analysis."
        ),
    )
    db.add(doc)
    for p in pdf.pages:
        db.add(
            DocumentPage(
                document_id=doc_id,
                page_number=p.page_number,
                text=p.text,
                char_count=len(p.text),
                image_count=p.image_count,
            )
        )
    db.commit()  # chunking + embeddings happen in the workflow's text_extraction node
    return doc


def index_chunks(db: Session, doc: Document, pages: list[tuple[int, str]]) -> int:
    """(Re)build the pgvector index of one document."""
    db.execute(delete(Chunk).where(Chunk.document_id == doc.id))
    chunks = chunk_pages(pages)
    suspicious_pages = {h.page for h in scan_for_injection(pages)}
    vectors, _ = embed_texts([neutralize(c.text) for c in chunks])
    for c, v in zip(chunks, vectors, strict=True):
        db.add(
            Chunk(
                tenant_id=doc.tenant_id,
                document_id=doc.id,
                contract_id=doc.contract_id,
                page_number=c.page_number,
                section=c.section,
                text=c.text,
                embedding=v,
                suspicious=c.page_number in suspicious_pages,
            )
        )
    return len(chunks)
