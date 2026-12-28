"""MODEL layer: database tables, plus the queries on them in `queries.py`.

Every tenant-owned row carries tenant_id and every query filters on it. Nothing here knows about
HTTP or JSON responses.
"""

from app.models.account import AuthSession, Tenant, User
from app.models.base import EMBEDDING_DIM
from app.models.contract import Contract
from app.models.document import Chunk, Document, DocumentPage
from app.models.finding import Finding
from app.models.run import AnalysisRun, LLMCall

__all__ = [
    "EMBEDDING_DIM",
    "AnalysisRun",
    "AuthSession",
    "Chunk",
    "Contract",
    "Document",
    "DocumentPage",
    "Finding",
    "LLMCall",
    "Tenant",
    "User",
]
