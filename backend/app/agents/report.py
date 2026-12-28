"""Report Generation Agent. The report is assembled deterministically from verified facts and
findings; an LLM may only rephrase the executive summary, and its text is rejected if it
contains any figure that is not in the facts."""

import json
import re
from datetime import UTC, datetime

from pydantic import BaseModel

from app.agents.analysis import FindingDraft, eur
from app.services.llm import UsageLog, structured_call
from app.tools.money import amounts_in, parse_amount

DISCLAIMER = (
    "LeaseLens AI provides an automated analysis of your documents, not legal advice. "
    "Contractual facts are quoted from your documents with page references; calculations are "
    "deterministic; items marked 'AI interpretation' are assessments that a qualified adviser "
    "should confirm before you act."
)


class _Summary(BaseModel):
    executive_summary: str


def _fact(label: str, value: str | None, evidence: dict | None) -> dict:
    return {"label": label, "value": value, "evidence": evidence}


def build_report(
    contract: dict, financial: dict, findings: list[FindingDraft], usage: UsageLog, use_llm: bool
) -> dict:
    cur = financial.get("current", {})
    facts = [
        _fact("Tenant", contract.get("tenant_name"), contract.get("evidence", {}).get("tenant_name")),
        _fact("Landlord", contract.get("landlord_name"), contract.get("evidence", {}).get("landlord_name")),
        _fact(
            "Property", contract.get("property_address"), contract.get("evidence", {}).get("property_address")
        ),
        _fact(
            "Current monthly base rent",
            eur(parse_amount(cur.get("monthly_base_rent"))),
            cur.get("evidence", {}).get("monthly_base_rent"),
        ),
        _fact(
            "Monthly service charges",
            eur(parse_amount(cur.get("monthly_service_charges"))),
            cur.get("evidence", {}).get("monthly_service_charges"),
        ),
        _fact("Expected monthly payment", eur(parse_amount(cur.get("monthly_total"))), None),
        _fact("Annual rental expenditure", eur(parse_amount(cur.get("annual_total"))), None),
        _fact(
            "Rent per m²",
            eur(parse_amount(cur.get("rent_per_sqm"))),
            cur.get("evidence", {}).get("rental_area_sqm"),
        ),
    ]
    latest = financial.get("latest_invoice")
    over = parse_amount(financial.get("potential_monthly_overpayment")) or 0
    lines = []
    if contract.get("tenant_name"):
        lines.append(
            f"Lease of {contract.get('tenant_name')} at {contract.get('property_address') or 'the premises'}."
        )
    if cur.get("monthly_base_rent"):
        lines.append(
            f"Contractual base rent in force on {cur['reference_date']}: "
            f"{eur(parse_amount(cur['monthly_base_rent']))}; expected monthly payment "
            f"{eur(parse_amount(cur.get('monthly_total')))}."
        )
    if latest:
        lines.append(
            f"Latest invoice {latest['invoice_number']} charges {eur(parse_amount(latest['charged_total']))}."
        )
    if over and over > 0:
        lines.append(
            f"Potential overpayment {eur(over)} per month, "
            f"{eur(parse_amount(financial.get('projected_annual_impact')))} a year if repeated."
        )
    today = datetime.now(UTC).date().isoformat()
    deadlines = sorted(
        (
            f
            for f in findings
            if f.due_date
            and f.kind == "deadline"
            and f.due_date >= today
            and not f.title.startswith("Base rent changes")
        ),
        key=lambda f: f.due_date,
    )
    if deadlines:
        lines.append(f"Next action deadline: {deadlines[0].title}, due {deadlines[0].due_date}.")
    pending = [f for f in findings if f.requires_review]
    if pending:
        lines.append(f"{len(pending)} item(s) need human review before they are relied on.")
    summary = " ".join(lines)
    summary_source = "template"

    if use_llm and lines:
        allowed = set(
            amounts_in(summary + json.dumps(cur) + json.dumps(financial.get("latest_invoice") or {}))
        )
        prompt = (
            "Rewrite these verified facts as a clear 3-4 sentence executive summary for the "
            "tenant's management. Do not add facts, numbers, dates or advice.\n\nFACTS:\n" + summary
        )
        try:
            out = structured_call(_Summary, prompt, node="report", usage=usage, max_attempts=1)
            if all(a in allowed for a in amounts_in(out.executive_summary)) and not re.search(
                r"\b(?:must|sue|legally entitled|verklagen)\b", out.executive_summary, re.I
            ):
                summary, summary_source = out.executive_summary, "llm_checked"
        except Exception:  # noqa: BLE001,S110 - template summary stays
            pass

    recs = []
    for f in findings:
        if f.kind == "overpayment":
            recs.append(
                f"Ask the landlord in writing to correct {f.title.split(' on ')[-1]} and refund "
                f"{eur(f.amount)}; check every invoice since the terms changed."
            )
        elif f.kind == "deadline" and f.title.startswith("Termination"):
            recs.append(
                f"Diarise the termination notice deadline {f.due_date} with a reminder 3 months earlier."
            )
        elif f.kind == "deadline" and f.title.startswith("Renewal"):
            recs.append(f"Decide on the renewal option before {f.due_date}.")
        elif f.kind == "conflict":
            recs.append(f"Resolve: {f.title}.")
        elif f.kind == "security":
            recs.append(f"Verify the origin of the document flagged: {f.title}.")
    if any(f.kind == "risk" and "Index" in f.title for f in findings):
        recs.append("Budget for index-linked rent increases and verify any adjustment against VPI data.")
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "executive_summary": summary,
        "summary_source": summary_source,
        "facts": facts,
        "recommendations": list(dict.fromkeys(recs)),
        "pending_review": len(pending),
        "disclaimer": DISCLAIMER,
    }
