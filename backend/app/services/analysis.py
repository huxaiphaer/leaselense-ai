"""Starting the LangGraph workflow, and what has to be recalculated when its inputs change."""

import logging
import uuid
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.graph import analyze_contract, resume_after_review, run_document_analysis
from app.db import SessionLocal
from app.models import AnalysisRun, Document, Finding
from app.services.llm import UsageLog

log = logging.getLogger(__name__)


def pending_review_count(db: Session, contract_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Finding)
            .where(Finding.contract_id == contract_id, Finding.status == "pending_review")
        )
        or 0
    )


def mark_queued(db: Session, doc: Document) -> None:
    doc.status, doc.progress, doc.progress_message = "queued", 2, "Queued for analysis…"
    db.commit()


def analyze_now(db: Session, doc: Document) -> AnalysisRun:
    run = run_document_analysis(db, str(doc.id))
    db.refresh(doc)
    return run


def analyze_in_background(doc_id: uuid.UUID) -> None:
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


def recalculate(db: Session, contract_id: uuid.UUID) -> None:
    analyze_contract(db, str(contract_id), UsageLog(), date.today())


def remove_document(db: Session, doc: Document) -> None:
    contract_id = doc.contract_id
    Path(doc.storage_path).unlink(missing_ok=True)
    db.delete(doc)
    db.commit()
    if contract_id:
        # terms, figures, findings and the report must no longer rely on the deleted document
        recalculate(db, contract_id)


def record_review(db: Session, finding: Finding, *, approved: bool, note: str | None) -> None:
    """Human-in-the-loop decision. When no finding of the contract is pending any more, the
    paused workflow run is resumed: it loops back to the Verification Agent and, with the
    evidence now sufficient, generates the report (rejected findings are excluded)."""
    contract_id = finding.contract_id
    finding.status = "approved" if approved else "rejected"
    finding.review_note = note
    finding.reviewed_at = datetime.now(UTC)
    db.commit()
    all_decided = contract_id and not pending_review_count(db, contract_id)
    if all_decided and not resume_after_review(db, str(contract_id)):
        recalculate(db, contract_id)
    db.expire_all()
