# 0007: MVC structure for the API

**Status:** accepted

## Context
Route handlers had grown to contain SQL, portfolio calculations and response formatting. A tenant
filter could be forgotten in any of them, and the dashboard maths could only be tested through HTTP.

## Decision
Split the API into:

* **models** (`app/models/`): the tables, nothing else;
* **views** (`app/views/`): the FastAPI routers. A route only reads the request and calls one
  controller function; controller errors become status codes in `views/errors.py`;
* **controllers** (`app/controllers/`): the queries (always filtered on the tenant), the calculations
  and the response building, with no knowledge of HTTP.

MVC has no slot for long-running use cases, so these stay in `services/`, `agents/` and `tools/`,
called by controllers. Request and response shapes live in `app/schemas.py`.

`tests/test_architecture.py` checks the import rules and that routes hold no logic, so the structure
cannot erode unnoticed. *Revised 2026-12-29:* the first version put the queries in `models/queries.py`
and called the routers "controllers"; the owner asked for routers in views and query logic in
controllers.

## Consequences
* Every read behind an endpoint sits in its resource's controller, next to the logic using it; each
  filters on the tenant, and `tests/test_controllers.py` checks isolation without HTTP.
* The generated OpenAPI document is identical before and after the change: no client had to change.
* A new endpoint touches up to three small files instead of one larger one.
