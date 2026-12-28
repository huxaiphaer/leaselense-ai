# 0007: MVC structure for the API

**Status:** accepted

## Context
Route handlers had grown to contain SQL, portfolio calculations and response formatting. A tenant
filter could be forgotten in any of them, and the dashboard maths could only be tested through HTTP.

## Decision
Split the API into models (tables and `queries.py`), views (response schemas and pure presenter
functions) and controllers (thin routers). MVC has no slot for long-running use cases, so these stay in
`services/`, `agents/` and `tools/`, called by controllers and unaware of HTTP.

`tests/test_architecture.py` checks the import rules, so the structure cannot erode unnoticed.

## Consequences
* Nearly all reads behind the endpoints sit in one file, which makes tenant isolation easy to review.
* The generated OpenAPI document is identical before and after the change: no client had to change.
* A new endpoint touches up to three small files instead of one larger one.
