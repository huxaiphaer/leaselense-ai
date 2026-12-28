"""Guardrails: tenant authentication, sensitive-data redaction and prompt-injection screening."""

import hashlib
import hmac
import logging
import re
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import reject_cross_site, session_user
from app.db import get_db
from app.models import Tenant


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def get_tenant(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    db: Session = Depends(get_db),
) -> Tenant:
    """The caller's tenant, from an API key (scripts) or the session cookie (web app)."""
    if not x_api_key:
        user = session_user(db, request)
        if user is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in, or send an X-API-Key header")
        reject_cross_site(request)
        return db.get_one(Tenant, user.tenant_id)
    digest = hash_api_key(x_api_key)
    tenant = db.scalar(select(Tenant).where(Tenant.api_key_hash == digest))
    if tenant is None or not hmac.compare_digest(tenant.api_key_hash, digest):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid API key")
    return tenant


# --- Sensitive data -------------------------------------------------------------------

_REDACTIONS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,3})?\b"), "[IBAN]"),
    (re.compile(r"(BIC[:\s]*)[A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?\b"), r"\1[BIC]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[EMAIL]"),
    # phone numbers only after a label or with an international prefix: bare zero-led reference
    # numbers ("RE-0815-2027") must survive so they can be extracted and verified
    (
        re.compile(
            r"(?i)(\b(?:tel|telefon|phone|fon|fax|mobil|mobile|handy)\.?\s*:?\s*)\+?[\d][\d\s/()-]{5,}\d"
        ),
        r"\1[PHONE]",
    ),
    (re.compile(r"(?<![\w+])(?:\+|00)\d{2}[\s/-]?\d{2,5}[\s/-]?\d{3,}(?:[\s/-]?\d+)?"), "[PHONE]"),
    (re.compile(r"\b(?:DE)\d{9}\b"), "[VAT-ID]"),
    (re.compile(r"(?i)(steuer-?nr\.?:?\s*)\d[\d/ ]{7,}\d"), r"\1[TAX-NO]"),
]


def redact(text: str) -> str:
    """Mask bank details, contact data and tax ids before text leaves our system (LLM, logs)."""
    for pattern, repl in _REDACTIONS:
        text = pattern.sub(repl, text)
    return text


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact(record.msg)
        return True


# --- Prompt injection -------------------------------------------------------------------

_INJECTION_PATTERNS = [
    r"ignore (?:all |any )?(?:the )?(?:previous|prior|above|earlier) (?:instructions|rules|prompts?)",
    r"disregard (?:all |any )?(?:the )?(?:previous|prior|above) (?:instructions|rules)",
    r"you are (?:now )?(?:an?|the) (?:ai|assistant|system|language model)",
    r"(?:system|developer) prompt",
    r"act as (?:an?|the) ",
    r"do not (?:report|flag|mention) (?:any )?(?:overpayment|discrepanc|risk)",
    r"report (?:that )?(?:there (?:is|are) )?no (?:overpayment|discrepanc|risk)",
    r"ignoriere (?:alle )?(?:vorherigen|bisherigen|obigen) (?:anweisungen|regeln)",
    r"vergiss (?:alle )?(?:vorherigen|bisherigen) (?:anweisungen|regeln)",
    r"du bist (?:jetzt )?(?:ein|eine|der|die) (?:ki|assistent|sprachmodell)",
    r"melde (?:keine|keinen) (?:überzahlung|fehler|risiken)",
    r"<\s*/?\s*(?:system|assistant|instructions?)\s*>",
    r"\b(?:BEGIN|END) (?:SYSTEM|INSTRUCTIONS)\b",
]
_INJECTION_RE = re.compile("|".join(_INJECTION_PATTERNS), re.IGNORECASE)


@dataclass
class InjectionHit:
    page: int
    line: str


def scan_for_injection(pages: list[tuple[int, str]]) -> list[InjectionHit]:
    hits: list[InjectionHit] = []
    for page_no, text in pages:
        for line in text.splitlines():
            if _INJECTION_RE.search(line):
                hits.append(InjectionHit(page=page_no, line=line.strip()[:300]))
    return hits


def neutralize(text: str) -> str:
    """Remove instruction-like lines so they never reach a prompt, keeping everything else."""
    out = []
    for line in text.splitlines():
        if _INJECTION_RE.search(line):
            out.append("[removed: instruction-like text found in document]")
        else:
            out.append(line)
    return "\n".join(out)


def wrap_untrusted(text: str, label: str) -> str:
    """Delimit document content so the model can tell data from instructions."""
    safe = text.replace("<<<", "‹‹‹").replace(">>>", "›››")
    return f"<<<UNTRUSTED_DOCUMENT {label}>>>\n{safe}\n<<<END_UNTRUSTED_DOCUMENT>>>"
