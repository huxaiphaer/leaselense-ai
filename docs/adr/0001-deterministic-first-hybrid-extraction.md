# ADR 0001: Deterministic-first, hybrid extraction with self-consistency

Status: accepted

## Context
Lease analysis drives money decisions. LLMs extract well but can invent values or cite the wrong
page. The brief requires "never invent missing information" and evidence for every field.

## Decision
Run a deterministic German/English rule extractor and (when configured) an LLM extractor with
Pydantic structured outputs. Both return `{value, page, quote}`. `verify_field` accepts a value only
if the quote is on the page (whitespace/OCR tolerant) and the value is derivable from the quote.
When both extractors verify and agree, confidence is 1.0; when they disagree the field becomes a
`conflict` (null) for human review.

## Consequences
* Works with no API key (CI, demos, offline), at zero cost.
* Hallucinated values cannot pass: tests inject fake quotes and wrong figures.
* Rules need maintenance for new layouts; the LLM covers variety, the rules provide a cross-check.
