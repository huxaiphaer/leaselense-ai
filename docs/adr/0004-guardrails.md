# ADR 0004: Guardrails for untrusted documents and generated text

Status: accepted

## Decision
* Injection: regex screen (English + German) per line; flagged lines are removed from prompts and
  raise a `security` finding; all document text is wrapped in untrusted-data markers.
* Redaction of IBAN, BIC, e-mail, phone and tax ids before LLM calls and in logs.
* Generated text: report summaries and chat answers may only contain amounts that appear in the
  verified facts or retrieved passages; chat answers without valid citations are withheld.
* Every finding is labelled `contractual_fact`, `calculation` or `ai_interpretation`; a disclaimer
  says the product is not legal advice.
* Token usage, cost (configurable price per million tokens) and latency are recorded per LLM call.
