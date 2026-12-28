"""Document Classification Agent: deterministic keyword scoring first, LLM only when unsure."""

import re
from typing import Literal

from pydantic import BaseModel, Field

from app.security import neutralize, redact, wrap_untrusted
from app.services.llm import LLMUnavailable, UsageLog, structured_call

_SIGNALS: dict[str, list[str]] = {
    "lease_agreement": [
        r"gewerbe-?mietvertrag",
        r"\bmietvertrag\b",
        r"lease agreement",
        r"rental agreement",
        r"\bmietzeit\b",
        r"mietgegenstand|mietobjekt",
        r"commercial lease",
        r"term of (?:the )?lease",
    ],
    "amendment": [
        r"\bnachtrag\b",
        r"änderungsvereinbarung",
        r"\bamendment\b",
        r"\baddendum\b",
        r"ergänzungsvereinbarung",
        r"wird wie folgt geändert",
        r"is amended as follows",
    ],
    "invoice": [
        r"\brechnung\b",
        r"\binvoice\b",
        r"rechnungs-?(?:nr|nummer|datum)",
        r"zahlungsziel|zahlbar bis|due date",
        r"leistungszeitraum",
        r"gesamtbetrag|amount due",
    ],
    "service_charge_statement": [
        r"nebenkostenabrechnung|betriebskostenabrechnung",
        r"service charge statement",
        r"abrechnungszeitraum",
        r"umlageschlüssel|allocation key",
        r"nachzahlung|guthaben",
    ],
    "rent_adjustment_letter": [
        r"mieterhöhung(?!s)|mietanpassung|indexanpassung",
        r"rent (?:adjustment|increase) notice",
        r"anpassung der miete",
        r"verbraucherpreisindex.*gestiegen|index has risen",
    ],
}
# a title on page one outweighs passing mentions in the body
_TITLE_WEIGHT = 4


class ClassificationResult(BaseModel):
    doc_type: str
    confidence: float
    method: Literal["rules", "llm"]
    scores: dict[str, float] = Field(default_factory=dict)


class _LLMClass(BaseModel):
    doc_type: Literal[
        "lease_agreement",
        "amendment",
        "invoice",
        "service_charge_statement",
        "rent_adjustment_letter",
        "unknown",
    ]
    confidence: float = Field(ge=0, le=1)
    reason: str


def classify_rules(pages: list[tuple[int, str]]) -> ClassificationResult:
    first = pages[0][1] if pages else ""
    title = "\n".join(first.splitlines()[:8]).lower()
    body = "\n".join(t for _, t in pages).lower()
    scores: dict[str, float] = {}
    for doc_type, pats in _SIGNALS.items():
        s = 0.0
        for p in pats:
            if re.search(p, title):
                s += _TITLE_WEIGHT
            s += min(len(re.findall(p, body)), 3)
        scores[doc_type] = s
    # an amendment always mentions the lease it amends; a letter mentions rent; don't let
    # those references drown the real type
    if scores["amendment"] >= _TITLE_WEIGHT:
        scores["lease_agreement"] *= 0.3
    if scores["invoice"] >= _TITLE_WEIGHT:
        scores["lease_agreement"] *= 0.3
    total = sum(scores.values())
    best = max(scores, key=scores.get)
    if total == 0:
        return ClassificationResult(doc_type="unknown", confidence=0.0, method="rules", scores=scores)
    return ClassificationResult(
        doc_type=best, confidence=round(scores[best] / total, 3), method="rules", scores=scores
    )


def classify(pages: list[tuple[int, str]], usage: UsageLog, use_llm: bool) -> ClassificationResult:
    result = classify_rules(pages)
    if result.confidence >= 0.6 or not use_llm:
        return result
    sample = "\n\n".join(f"[page {n}]\n{t[:1500]}" for n, t in pages[:2])
    prompt = (
        "Classify this document as one of: lease_agreement, amendment, invoice, "
        "service_charge_statement, rent_adjustment_letter, unknown.\n\n"
        + wrap_untrusted(redact(neutralize(sample)), "for classification")
    )
    try:
        out = structured_call(_LLMClass, prompt, node="classify", usage=usage)
    except (LLMUnavailable, Exception):  # noqa: BLE001 - fall back to the rule result
        return result
    return ClassificationResult(
        doc_type=out.doc_type, confidence=out.confidence, method="llm", scores=result.scores
    )
