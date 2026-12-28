"""Financial Analysis, Risk Detection and Verification logic: pure, deterministic functions over
verified extractions. The LangGraph nodes call these; tests call them directly."""

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from dateutil.relativedelta import relativedelta

from app.agents.extraction import quote_on_page
from app.tools.finance import (
    calculate_annual_rent,
    calculate_monthly_rent,
    calculate_notice_deadline,
    calculate_rent_per_sqm,
    detect_overpayments,
)
from app.tools.money import parse_amount

TERM_KEYS = ("monthly_base_rent", "monthly_service_charges", "end_date")
LINE_LABELS = {"monthly_base_rent": "Base rent", "monthly_service_charges": "Service charges"}


@dataclass
class Doc:
    """A document with its verified extraction, as the analysis sees it."""

    id: str
    filename: str
    doc_type: str
    fields: dict  # name -> stored field dict (value serialized, page, quote, validation_status)
    pages: dict[int, str]
    created_at: str = ""
    security_flags: list = field(default_factory=list)

    def value(self, name: str):
        f = self.fields.get(name)
        if not f or f.get("validation_status") != "verified":
            return None
        return f.get("value")

    def evidence(self, name: str) -> dict | None:
        f = self.fields.get(name)
        if not f or f.get("validation_status") != "verified":
            return None
        return {
            "document_id": self.id,
            "document": self.filename,
            "doc_type": self.doc_type,
            "field": name,
            "page": f.get("page"),
            "quote": f.get("quote"),
        }


@dataclass
class FindingDraft:
    kind: str
    severity: str
    basis: str  # contractual_fact | calculation | ai_interpretation
    title: str
    description: str
    evidence: list[dict]
    amount: Decimal | None = None
    annual_impact: Decimal | None = None
    due_date: str | None = None
    confidence: float = 1.0
    requires_review: bool = False
    document_id: str | None = None
    data: dict = field(default_factory=dict)

    @property
    def fingerprint(self) -> str:
        key = f"{self.kind}|{self.title}|{self.data.get('key', '')}"
        return hashlib.sha1(key.encode()).hexdigest()[:20]  # noqa: S324 - not security relevant


def _d(v) -> date | None:
    return date.fromisoformat(v) if isinstance(v, str) else v


def _money(v) -> Decimal | None:
    return parse_amount(v) if v is not None else None


def eur(v: Decimal | None) -> str:
    if v is None:
        return "n/a"
    s = f"{v:,.2f}"
    return "€" + s


# --- terms with supersession ------------------------------------------------------------


def build_terms(lease: Doc | None, amendments: list[Doc]) -> dict:
    """Timeline per term: the lease sets the initial value, each amendment (ordered by effective
    date) supersedes it from its effective date. Returns serializable data with evidence."""
    timeline: dict[str, list[dict]] = {k: [] for k in TERM_KEYS}
    start = _d(lease.value("start_date")) if lease else None
    if lease:
        for k in TERM_KEYS:
            if lease.value(k) is not None:
                timeline[k].append(
                    {
                        "value": lease.value(k),
                        "effective_from": start.isoformat() if start else None,
                        "source": "lease_agreement",
                        "evidence": lease.evidence(k),
                    }
                )
    eff_sorted = sorted(
        (a for a in amendments if a.value("amendment_effective_date")),
        key=lambda a: (a.value("amendment_effective_date"), a.created_at),
    )
    for a in eff_sorted:
        for k in TERM_KEYS:
            if a.value(k) is not None:
                timeline[k].append(
                    {
                        "value": a.value(k),
                        "effective_from": a.value("amendment_effective_date"),
                        "source": "amendment",
                        "evidence": a.evidence(k),
                        "effective_evidence": a.evidence("amendment_effective_date"),
                    }
                )
    static = {}
    if lease:
        for k in (
            "tenant_name",
            "landlord_name",
            "property_address",
            "rental_area_sqm",
            "security_deposit",
            "start_date",
            "termination_notice_months",
            "contract_reference",
        ):
            static[k] = {"value": lease.value(k), "evidence": lease.evidence(k)}
    return {"timeline": timeline, "static": static}


def term_at(terms: dict, key: str, on: date) -> dict | None:
    """The entry in force on a date; later effective dates supersede earlier ones."""
    best = None
    for entry in terms["timeline"].get(key, []):
        eff = _d(entry["effective_from"])
        if eff is None or eff <= on:
            best = entry
    return best


def reference_date(today: date, invoices: list[Doc]) -> date:
    """'Current' means today, or the latest billed month if invoices are already issued for
    the future (as in the demo, where February 2027 is invoiced in advance)."""
    periods = [_d(i.value("billing_period")) for i in invoices if i.value("billing_period")]
    return max([today, *periods])


# --- financial analysis -----------------------------------------------------------------


def financial_analysis(terms: dict, invoices: list[Doc], today: date) -> tuple[dict, list[FindingDraft]]:
    findings: list[FindingDraft] = []
    ref = reference_date(today, invoices)
    base = term_at(terms, "monthly_base_rent", ref)
    svc = term_at(terms, "monthly_service_charges", ref)
    area = terms["static"].get("rental_area_sqm", {}).get("value")
    base_v, svc_v = _money(base and base["value"]), _money(svc and svc["value"])
    monthly_total = calculate_monthly_rent(base_v, svc_v) if base_v is not None else None
    current = {
        "reference_date": ref.isoformat(),
        "monthly_base_rent": str(base_v) if base_v is not None else None,
        "monthly_service_charges": str(svc_v) if svc_v is not None else None,
        "monthly_total": str(monthly_total) if monthly_total is not None else None,
        "annual_total": str(calculate_annual_rent(monthly_total)) if monthly_total is not None else None,
        "rent_per_sqm": (
            str(calculate_rent_per_sqm(base_v, _money(area))) if base_v is not None and area else None
        ),
        "rental_area_sqm": area,
        "evidence": {
            "monthly_base_rent": base and base["evidence"],
            "monthly_service_charges": svc and svc["evidence"],
            "rental_area_sqm": terms["static"].get("rental_area_sqm", {}).get("evidence"),
        },
        "superseded": [
            {"term": k, **e}
            for k in TERM_KEYS
            for e in terms["timeline"][k]
            if e is not term_at(terms, k, ref) and _d(e["effective_from"]) and _d(e["effective_from"]) <= ref
        ],
        "scheduled": [
            {"term": k, **e}
            for k in TERM_KEYS
            for e in terms["timeline"][k]
            if _d(e["effective_from"]) and _d(e["effective_from"]) > ref
        ],
    }

    invoice_results = []
    total_over = Decimal("0.00")
    for inv in sorted(invoices, key=lambda i: i.value("billing_period") or ""):
        period = _d(inv.value("billing_period"))
        if period is None:
            continue
        expected, charged, exp_ev = {}, {}, {}
        for k, label in LINE_LABELS.items():
            entry = term_at(terms, k, period)
            if entry is not None and inv.value(k) is not None:
                expected[label] = _money(entry["value"])
                charged[label] = _money(inv.value(k))
                exp_ev[label] = [e for e in (entry["evidence"], entry.get("effective_evidence")) if e]
        result = detect_overpayments(expected, charged)
        total = _money(inv.value("total_amount"))
        inv_number = inv.value("invoice_number") or inv.filename
        invoice_results.append(
            {
                "document_id": inv.id,
                "invoice_number": inv_number,
                "billing_period": period.isoformat(),
                "expected_total": str(result.expected_total),
                "charged_total": str(total if total is not None else result.charged_total),
                "monthly_overpayment": str(result.monthly_overpayment),
                "annual_impact": str(result.annual_impact),
                "lines": [c.model_dump(mode="json") for c in result.comparisons],
            }
        )
        for c in result.comparisons:
            if c.difference > 0:
                findings.append(
                    FindingDraft(
                        kind="overpayment",
                        severity="high",
                        basis="calculation",
                        title=f"{c.item} overcharged on invoice {inv_number}",
                        description=(
                            f"Invoice {inv_number} for {period:%B %Y} charges {eur(c.charged)} {c.item.lower()}, "
                            f"but the contract terms in force for that month set {eur(c.expected)}. "
                            f"Difference {eur(c.difference)} per month, {eur(calculate_annual_rent(c.difference))} "
                            "a year if repeated."
                        ),
                        evidence=[
                            *exp_ev[c.item],
                            inv.evidence({v: k for k, v in LINE_LABELS.items()}[c.item]),
                        ],
                        amount=c.difference,
                        annual_impact=calculate_annual_rent(c.difference),
                        document_id=inv.id,
                        data={"key": f"{inv.id}:{c.item}", "period": period.isoformat()},
                    )
                )
            elif c.difference < 0:
                findings.append(
                    FindingDraft(
                        kind="undercharge",
                        severity="low",
                        basis="calculation",
                        title=f"{c.item} below contract on invoice {inv_number}",
                        description=f"Charged {eur(c.charged)}, contract sets {eur(c.expected)}. The landlord "
                        "may claim the difference later.",
                        evidence=[
                            *exp_ev[c.item],
                            inv.evidence({v: k for k, v in LINE_LABELS.items()}[c.item]),
                        ],
                        amount=c.difference,
                        document_id=inv.id,
                        data={"key": f"{inv.id}:{c.item}"},
                    )
                )
        total_over += result.monthly_overpayment
        lines = [_money(inv.value(k)) for k in LINE_LABELS]
        line_sum = sum((v for v in lines if v is not None), Decimal("0.00"))
        # only when every known line is verified; invoices with VAT or extra lines are not "wrong"
        has_extra = any(
            re.search(r"umsatzsteuer|mwst|ust\.|\bvat\b|sonstige|other", t, re.I) for t in inv.pages.values()
        )
        if total is not None and None not in lines and not has_extra and total != line_sum:
            findings.append(
                FindingDraft(
                    kind="invoice_error",
                    severity="medium",
                    basis="calculation",
                    title=f"Invoice {inv_number} total does not add up",
                    description=f"Lines add to {eur(line_sum)} but the total says {eur(total)}.",
                    evidence=[inv.evidence("total_amount")],
                    amount=total - line_sum,
                    document_id=inv.id,
                    data={"key": inv.id},
                )
            )
    latest = invoice_results[-1] if invoice_results else None
    summary = {
        "current": current,
        "invoices": invoice_results,
        "latest_invoice": latest,
        "potential_monthly_overpayment": latest["monthly_overpayment"] if latest else "0.00",
        "projected_annual_impact": latest["annual_impact"] if latest else "0.00",
        "total_overpaid_to_date": str(total_over),
    }
    return summary, findings


# --- risk detection ---------------------------------------------------------------------


def _severity_for(due: date, today: date) -> str:
    if due < today:
        return "high"
    months = (due.year - today.year) * 12 + due.month - today.month
    return "high" if months <= 6 else "medium" if months <= 12 else "low"


def detect_risks(
    lease: Doc | None, amendments: list[Doc], letters: list[Doc], today: date, terms: dict
) -> list[FindingDraft]:
    out: list[FindingDraft] = []
    if lease is None:
        return out
    end = _d(lease.value("end_date"))
    end_evidence = [lease.evidence("end_date")]
    end_entry = term_at(terms, "end_date", today)
    if end_entry:
        end = _d(end_entry["value"])
        # cite the document that set the end date in force (an amendment may have extended it)
        end_evidence = [end_entry.get("evidence"), end_entry.get("effective_evidence")]
    notice = lease.value("termination_notice_months")
    if end and notice:
        deadline = calculate_notice_deadline(end, int(notice))
        out.append(
            FindingDraft(
                kind="deadline",
                severity=_severity_for(deadline, today),
                basis="calculation",
                title="Termination notice deadline",
                description=(
                    f"The lease ends on {end:%d.%m.%Y}. With {notice} months' notice, notice "
                    f"must reach the landlord by {deadline:%d.%m.%Y} (calculated). Check the "
                    "clause for form requirements (e.g. written form)."
                ),
                evidence=[e for e in (*end_evidence, lease.evidence("termination_notice_months")) if e],
                due_date=deadline.isoformat(),
                data={"key": "notice"},
            )
        )
    elif lease:
        out.append(
            FindingDraft(
                kind="missing_evidence",
                severity="high",
                basis="contractual_fact",
                title="Notice deadline cannot be calculated",
                description="The end date or the notice period could not be established from the "
                "documents, so no termination deadline is shown. Please check manually.",
                evidence=[],
                requires_review=True,
                confidence=0.0,
                data={"key": "notice"},
            )
        )

    renewal = lease.fields.get("renewal_options", {})
    if renewal.get("validation_status") == "verified":
        quote = renewal.get("quote") or ""
        m = re.search(
            r"(\d+|neun|sechs|drei|zwölf|nine|six|three|twelve)\s+(?:monate|months)\s+vor\s+ablauf|"
            r"(\d+|nine|six|three|twelve)\s+months\s+before",
            quote,
            re.I,
        )
        words = {"neun": 9, "sechs": 6, "drei": 3, "zwölf": 12, "nine": 9, "six": 6, "three": 3, "twelve": 12}
        if m and end:
            raw = (m.group(1) or m.group(2)).lower()
            months = int(raw) if raw.isdigit() else words[raw]
            due = end - relativedelta(months=months)
            out.append(
                FindingDraft(
                    kind="deadline",
                    severity=_severity_for(due, today),
                    basis="calculation",
                    title="Renewal option exercise deadline",
                    description=f"The renewal option must be exercised {months} months before the lease "
                    f"ends, i.e. by about {due:%d.%m.%Y} (calculated).",
                    evidence=[lease.evidence("renewal_options")],
                    due_date=due.isoformat(),
                    data={"key": "renewal"},
                )
            )

    all_text = " ".join(lease.pages.values())
    auto = re.search(
        r"[^.]*verlängert sich[^.]*(?:jahr|monat)[^.]*\.|[^.]*(?:automatically|shall be) "
        r"(?:renewed|extended)[^.]*\.",
        all_text,
        re.I,
    )
    if auto:
        quote = re.sub(r"\s+", " ", auto.group(0)).strip()
        page = _page_of(lease, quote)
        out.append(
            FindingDraft(
                kind="risk",
                severity="medium",
                basis="contractual_fact",
                title="Automatic renewal if notice is missed",
                description="The lease renews automatically unless terminated in time. Missing the "
                "notice deadline extends the rent commitment.",
                evidence=[_ev(lease, page, quote)],
                data={"key": "auto_renewal"},
            )
        )

    if lease.value("index_clause"):
        out.append(
            FindingDraft(
                kind="risk",
                severity="medium",
                basis="contractual_fact",
                title="Index-linked rent (Wertsicherungsklausel)",
                description="The base rent can change with the consumer price index (VPI). Budget for "
                "increases and check any adjustment letter against the index figures.",
                evidence=[lease.evidence("index_clause")],
                data={"key": "index"},
            )
        )

    maint = lease.fields.get("maintenance_responsibilities", {})
    if maint.get("validation_status") == "verified":
        quote = maint.get("quote") or ""
        tenant_bears = re.search(
            r"mieter\s+trägt|trägt\s+der\s+mieter|tenant\s+(?:shall\s+)?(?:bear|be\s+responsible)",
            quote,
            re.I,
        )
        if tenant_bears:
            caps = re.findall(r"\d{1,3}(?:\.\d{3})*,\d{2}\s?€|€\s?\d[\d,.]*", quote)
            sev = "medium" if caps else "high"
            out.append(
                FindingDraft(
                    kind="risk",
                    severity=sev,
                    basis="contractual_fact",
                    title="Tenant bears maintenance and repairs",
                    description=(
                        "Maintenance/repair costs are shifted to the tenant"
                        + (f", capped at {caps[0]} per year." if caps else " without a stated cap.")
                        + " Check what counts as maintenance versus structural repair."
                    ),
                    evidence=[lease.evidence("maintenance_responsibilities")],
                    data={"key": "maintenance"},
                )
            )

    dep, base = _money(lease.value("security_deposit")), _money(lease.value("monthly_base_rent"))
    if dep and base and dep > base * 3:
        out.append(
            FindingDraft(
                kind="risk",
                severity="medium",
                basis="calculation",
                title="Security deposit above three months' rent",
                description=f"The deposit {eur(dep)} exceeds three monthly base rents ({eur(base * 3)}). "
                "Unusual but not prohibited for commercial leases.",
                evidence=[lease.evidence("security_deposit")],
                data={"key": "deposit"},
            )
        )

    for a in amendments:
        eff = _d(a.value("amendment_effective_date"))
        if eff and eff > today and a.value("monthly_base_rent"):
            out.append(
                FindingDraft(
                    kind="deadline",
                    severity="low",
                    basis="contractual_fact",
                    title=f"Base rent changes to {eur(_money(a.value('monthly_base_rent')))} on {eff:%d.%m.%Y}",
                    description="An amendment changes the base rent from this date. Update standing orders.",
                    evidence=[a.evidence("monthly_base_rent"), a.evidence("amendment_effective_date")],
                    due_date=eff.isoformat(),
                    document_id=a.id,
                    data={"key": f"rentchange:{a.id}"},
                )
            )
    for letter in letters:
        out.append(
            FindingDraft(
                kind="risk",
                severity="medium",
                basis="ai_interpretation",
                title="Landlord demands a rent adjustment",
                description=(
                    f"A letter demands base rent {eur(_money(letter.value('monthly_base_rent')))}"
                    f" from {letter.value('amendment_effective_date') or 'an unstated date'}. "
                    "A letter is not an agreed amendment: check it against the index clause "
                    "before paying the new amount."
                ),
                evidence=[
                    e for e in (letter.evidence("monthly_base_rent"), letter.evidence("justification")) if e
                ],
                requires_review=True,
                confidence=0.6,
                document_id=letter.id,
                data={"key": f"letter:{letter.id}"},
            )
        )
    return out


def _page_of(doc: Doc, quote: str) -> int | None:
    for n, t in doc.pages.items():
        if quote_on_page(quote, t):
            return n
    return None


def _ev(doc: Doc, page: int | None, quote: str) -> dict:
    return {
        "document_id": doc.id,
        "document": doc.filename,
        "doc_type": doc.doc_type,
        "page": page,
        "quote": quote,
    }


# --- verification -----------------------------------------------------------------------

CRITICAL = {
    "lease_agreement": ("monthly_base_rent", "start_date", "end_date", "termination_notice_months"),
    "amendment": ("amendment_effective_date",),
    "invoice": ("billing_period", "monthly_base_rent", "total_amount"),
}


def verify(docs: list[Doc], findings: list[FindingDraft], contract_ref: str | None) -> list[FindingDraft]:
    """Verification Agent. Drops findings whose evidence is not in the source documents, adds
    conflict / missing-evidence findings and decides which items need a human."""
    checked: list[FindingDraft] = []
    leases = [d for d in docs if d.doc_type == "lease_agreement"]
    if len(leases) > 1:
        rents = {d.value("monthly_base_rent") for d in leases} - {None}
        if len(rents) > 1:
            checked.append(
                FindingDraft(
                    kind="conflict",
                    severity="high",
                    basis="contractual_fact",
                    title="Two rental agreements state different base rents",
                    description="More than one lease document is linked to this contract and they do "
                    "not agree. Confirm which one is valid.",
                    evidence=[
                        d.evidence("monthly_base_rent") for d in leases if d.evidence("monthly_base_rent")
                    ],
                    requires_review=True,
                    confidence=0.3,
                    data={"key": "lease_conflict"},
                )
            )
    amendments = [d for d in docs if d.doc_type == "amendment"]
    by_date: dict[str, list[Doc]] = {}
    for a in amendments:
        if a.value("amendment_effective_date"):
            by_date.setdefault(a.value("amendment_effective_date"), []).append(a)
    for eff, group in by_date.items():
        values = {a.value("monthly_base_rent") for a in group if a.value("monthly_base_rent")}
        if len(values) > 1:
            checked.append(
                FindingDraft(
                    kind="conflict",
                    severity="high",
                    basis="contractual_fact",
                    title=f"Conflicting amendments effective {eff}",
                    description="Several amendments set different base rents from the same date. "
                    "The analysis cannot tell which one supersedes the other; it uses the "
                    "most recently uploaded one until you confirm.",
                    evidence=[
                        a.evidence("monthly_base_rent") for a in group if a.evidence("monthly_base_rent")
                    ],
                    requires_review=True,
                    confidence=0.3,
                    data={"key": f"amend_conflict:{eff}"},
                )
            )
    lease_start = leases[0].value("start_date") if leases else None
    for a in amendments:
        eff = a.value("amendment_effective_date")
        if eff and lease_start and eff < lease_start:
            checked.append(
                FindingDraft(
                    kind="conflict",
                    severity="medium",
                    basis="contractual_fact",
                    title="Amendment takes effect before the lease starts",
                    description=f"Effective {eff}, lease starts {lease_start}.",
                    evidence=[a.evidence("amendment_effective_date")],
                    requires_review=True,
                    confidence=0.4,
                    document_id=a.id,
                    data={"key": f"amend_early:{a.id}"},
                )
            )
    for d in docs:
        ref = d.value("contract_reference")
        if contract_ref and ref and ref != contract_ref:
            checked.append(
                FindingDraft(
                    kind="conflict",
                    severity="medium",
                    basis="contractual_fact",
                    title=f"{d.filename} references another contract",
                    description=f"It cites contract {ref}, this contract is {contract_ref}.",
                    evidence=[d.evidence("contract_reference")],
                    requires_review=True,
                    confidence=0.4,
                    document_id=d.id,
                    data={"key": f"ref:{d.id}"},
                )
            )
        for name in CRITICAL.get(d.doc_type, ()):
            f = d.fields.get(name, {})
            if f.get("validation_status") != "verified":
                checked.append(
                    FindingDraft(
                        kind="missing_evidence",
                        severity="medium",
                        basis="contractual_fact",
                        title=f"{f.get('label', name)} not established in {d.filename}",
                        description=(
                            f"The value could not be verified ({f.get('validation_status', 'not_found')}"
                            + (f": {f['reason']}" if f.get("reason") else "")
                            + "). It is left empty rather than guessed."
                        ),
                        evidence=[],
                        requires_review=True,
                        confidence=0.0,
                        document_id=d.id,
                        data={
                            "key": f"missing:{d.id}:{name}",
                            "field": name,
                            "rejected": f.get("rejected_value"),
                        },
                    )
                )
        for flag in d.security_flags:
            checked.append(
                FindingDraft(
                    kind="security",
                    severity="high",
                    basis="contractual_fact",
                    title=f"Instruction-like text in {d.filename}",
                    description="The document contains text that tries to instruct an AI system. It was "
                    "removed from all prompts and treated as data. Check where the file came from.",
                    evidence=[_ev(d, flag["page"], flag["line"])],
                    requires_review=True,
                    document_id=d.id,
                    data={"key": f"inj:{d.id}:{flag['page']}:{flag['line'][:40]}"},
                )
            )
    return _check_evidence(docs, findings + checked)


def _check_evidence(docs: list[Doc], findings: list[FindingDraft]) -> list[FindingDraft]:
    """Every finding, including those generated here, must be backed by quotations that are
    really on the cited pages; otherwise it is downgraded and sent to review."""
    by_id = {d.id: d for d in docs}
    checked: list[FindingDraft] = []
    for f in findings:
        f.evidence = [e for e in f.evidence if e]
        ok = []
        for e in f.evidence:
            d = by_id.get(e.get("document_id"))
            if (
                d
                and e.get("quote")
                and e.get("page") in d.pages
                and quote_on_page(e["quote"], d.pages[e["page"]])
            ):
                e["verified"] = True
                ok.append(e)
        if f.kind == "missing_evidence":
            checked.append(f)
            continue
        if not ok:
            # an unsupported claim is never shown as a fact
            f.requires_review = True
            f.confidence = min(f.confidence, 0.2)
            f.basis = "ai_interpretation"
            f.description = "UNVERIFIED: no supporting quotation was found. " + f.description
        elif len(ok) < len(f.evidence):
            f.confidence = min(f.confidence, 0.6)
            f.requires_review = True
        f.evidence = ok or f.evidence
        checked.append(f)

    return checked


def draft_to_dict(d: FindingDraft) -> dict:
    out = {k: getattr(d, k) for k in FindingDraft.__dataclass_fields__}
    for k in ("amount", "annual_impact"):
        out[k] = str(out[k]) if out[k] is not None else None
    return out


def draft_from_dict(d: dict) -> FindingDraft:
    d = dict(d)
    for k in ("amount", "annual_impact"):
        d[k] = Decimal(d[k]) if d.get(k) is not None else None
    return FindingDraft(**d)
