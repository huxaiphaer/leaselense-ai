from app.assistant.chat import ChatResult
from app.models import Contract, Finding
from app.views.schemas import ChatResponse, ContractDetail, ContractSummary, FindingOut

_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def contract_summary(c: Contract, documents: int, open_risks: int) -> ContractSummary:
    financial = c.financial or {}
    return ContractSummary(
        id=c.id,
        title=c.title or c.reference or "Contract",
        reference=c.reference,
        tenant_name=c.tenant_name,
        landlord_name=c.landlord_name,
        property_address=c.property_address,
        review_status=c.review_status,
        document_count=documents,
        monthly_total=financial.get("current", {}).get("monthly_total"),
        potential_monthly_overpayment=financial.get("potential_monthly_overpayment"),
        open_risks=open_risks,
        updated_at=c.updated_at,
    )


def contract_detail(c: Contract, documents: int, open_risks: int) -> ContractDetail:
    docs = sorted(c.documents, key=lambda d: d.created_at)
    lease = next((d for d in reversed(docs) if d.doc_type == "lease_agreement" and d.extraction), None)
    return ContractDetail(
        **contract_summary(c, documents, open_risks).model_dump(),
        terms=c.terms or {},
        financial=c.financial or {},
        report=c.report or {},
        documents=docs,
        fields=lease.extraction.get("fields", {}) if lease else {},
    )


def risks_by_urgency(findings: list[Finding]) -> list[Finding]:
    return sorted(findings, key=lambda f: (_SEVERITY_ORDER.get(f.severity, 3), f.due_date or "9999"))


def financial_analysis(c: Contract, findings: list[Finding]) -> dict:
    return {
        "contract_id": str(c.id),
        "terms": c.terms or {},
        **(c.financial or {}),
        "findings": [FindingOut.model_validate(f).model_dump(mode="json") for f in findings],
    }


def contract_report(c: Contract) -> dict:
    return {"contract_id": str(c.id), "title": c.title, **(c.report or {})}


def chat_answer(r: ChatResult) -> ChatResponse:
    return ChatResponse(
        answer=r.answer,
        citations=r.citations,
        insufficient_evidence=r.insufficient_evidence,
        basis=r.basis,
        mode=r.mode,
        disclaimer=r.disclaimer,
        usage=r.usage,
        retrieval=r.retrieval,
    )
