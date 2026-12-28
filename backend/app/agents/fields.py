"""Field catalogue per document type: what to extract and how to parse/verify each value."""

from dataclasses import dataclass
from typing import Literal

Kind = Literal["money", "date", "month", "months", "number", "text", "clause"]

DOC_TYPES = (
    "lease_agreement",
    "amendment",
    "invoice",
    "service_charge_statement",
    "rent_adjustment_letter",
)

DOC_TYPE_LABELS = {
    "lease_agreement": "Rental agreement",
    "amendment": "Contract amendment",
    "invoice": "Rent invoice",
    "service_charge_statement": "Service charge statement",
    "rent_adjustment_letter": "Rent adjustment letter",
    "unknown": "Unknown",
}


@dataclass(frozen=True)
class FieldSpec:
    name: str
    label: str
    kind: Kind
    description: str
    critical: bool = False  # missing/unsupported critical fields go to human review


LEASE_FIELDS = [
    FieldSpec("contract_reference", "Contract reference", "text", "Contract or agreement number"),
    FieldSpec("tenant_name", "Tenant", "text", "Legal name of the tenant (Mieter)", True),
    FieldSpec("landlord_name", "Landlord", "text", "Legal name of the landlord (Vermieter)", True),
    FieldSpec("property_address", "Property address", "text", "Address of the rented premises", True),
    FieldSpec("rental_area_sqm", "Rental area (m²)", "number", "Rented area in square metres", True),
    FieldSpec(
        "monthly_base_rent",
        "Monthly base rent",
        "money",
        "Monthly net base rent (Grundmiete/Nettokaltmiete) in EUR",
        True,
    ),
    FieldSpec(
        "monthly_service_charges",
        "Monthly service charges",
        "money",
        "Monthly service charge prepayment (Nebenkosten/Betriebskosten) in EUR",
        True,
    ),
    FieldSpec(
        "security_deposit", "Security deposit", "money", "Security deposit (Kaution/Mietsicherheit) in EUR"
    ),
    FieldSpec("start_date", "Start date", "date", "Date the lease starts", True),
    FieldSpec("end_date", "End date", "date", "Date the fixed lease term ends", True),
    FieldSpec(
        "termination_notice_months",
        "Termination notice (months)",
        "months",
        "Notice period for termination, in months",
        True,
    ),
    FieldSpec(
        "renewal_options", "Renewal options", "clause", "Clause granting options to extend or renew the lease"
    ),
    FieldSpec(
        "rent_increase_clause",
        "Rent increase clause",
        "clause",
        "Clause allowing rent increases (Staffelmiete, Mieterhöhung)",
    ),
    FieldSpec(
        "index_clause",
        "Index-linked rent clause",
        "clause",
        "Clause linking rent to a price index (Indexmiete, VPI)",
    ),
    FieldSpec(
        "maintenance_responsibilities",
        "Maintenance responsibilities",
        "clause",
        "Who bears maintenance, repairs and decoration (Instandhaltung, Schönheitsreparaturen)",
    ),
    FieldSpec("tenant_obligations", "Tenant obligations", "clause", "Main obligations of the tenant"),
    FieldSpec("landlord_obligations", "Landlord obligations", "clause", "Main obligations of the landlord"),
]

AMENDMENT_FIELDS = [
    FieldSpec(
        "contract_reference",
        "Amended contract reference",
        "text",
        "Reference/number of the contract being amended",
        True,
    ),
    FieldSpec(
        "amendment_effective_date", "Effective date", "date", "Date from which the amendment applies", True
    ),
    FieldSpec(
        "monthly_base_rent",
        "New monthly base rent",
        "money",
        "New monthly base rent in EUR after the amendment",
    ),
    FieldSpec(
        "monthly_service_charges",
        "New monthly service charges",
        "money",
        "New monthly service charges in EUR, only if changed",
    ),
    FieldSpec("end_date", "New end date", "date", "New lease end date, only if changed"),
    FieldSpec(
        "supersession_clause",
        "Supersession clause",
        "clause",
        "Statement that other terms remain unchanged or are superseded",
    ),
]

INVOICE_FIELDS = [
    FieldSpec(
        "contract_reference", "Contract reference", "text", "Contract number referenced on the invoice"
    ),
    FieldSpec("invoice_number", "Invoice number", "text", "Invoice number", True),
    FieldSpec("invoice_date", "Invoice date", "date", "Date of the invoice"),
    FieldSpec("billing_period", "Billing period", "month", "Month the invoice covers", True),
    FieldSpec(
        "monthly_base_rent", "Base rent charged", "money", "Base rent charged on this invoice in EUR", True
    ),
    FieldSpec(
        "monthly_service_charges",
        "Service charges charged",
        "money",
        "Service charge prepayment charged in EUR",
        True,
    ),
    FieldSpec("total_amount", "Total invoiced", "money", "Total amount of the invoice in EUR", True),
]

STATEMENT_FIELDS = [
    FieldSpec("contract_reference", "Contract reference", "text", "Contract number referenced"),
    FieldSpec("statement_period", "Statement period", "text", "Period covered by the statement"),
    FieldSpec(
        "tenant_share_costs",
        "Tenant share of costs",
        "money",
        "Total service costs allocated to the tenant in EUR",
        True,
    ),
    FieldSpec(
        "prepayments_paid",
        "Prepayments paid",
        "money",
        "Total service charge prepayments paid by the tenant in EUR",
        True,
    ),
    FieldSpec("balance", "Balance", "money", "Balance: additional payment due or credit in EUR"),
]

LETTER_FIELDS = [
    FieldSpec("contract_reference", "Contract reference", "text", "Contract number referenced"),
    FieldSpec(
        "monthly_base_rent",
        "Claimed new base rent",
        "money",
        "New monthly base rent the landlord demands in EUR",
        True,
    ),
    FieldSpec(
        "amendment_effective_date",
        "Claimed effective date",
        "date",
        "Date from which the new rent is demanded",
        True,
    ),
    FieldSpec(
        "justification", "Stated justification", "clause", "Reason given (index change, clause, agreement)"
    ),
]

FIELDS_BY_TYPE: dict[str, list[FieldSpec]] = {
    "lease_agreement": LEASE_FIELDS,
    "amendment": AMENDMENT_FIELDS,
    "invoice": INVOICE_FIELDS,
    "service_charge_statement": STATEMENT_FIELDS,
    "rent_adjustment_letter": LETTER_FIELDS,
}
