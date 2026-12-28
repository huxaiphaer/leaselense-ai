from app.models import AnalysisRun, Document
from app.views.schemas import AnalyzeResponse, DocumentDetail, DocumentOut


def document_detail(doc: Document, run: AnalysisRun | None) -> DocumentDetail:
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


def analysis_status(
    doc: Document, message: str | None = None, run: AnalysisRun | None = None
) -> AnalyzeResponse:
    return AnalyzeResponse(
        document_id=doc.id,
        status=doc.status,
        run_id=run.id if run else None,
        message=doc.progress_message or "" if message is None else message,
    )


def demo_loaded(docs: list[Document]) -> dict:
    return {
        "documents": [
            {"document_id": str(d.id), "filename": d.filename, "status": d.status, "doc_type": d.doc_type}
            for d in docs
        ]
    }
