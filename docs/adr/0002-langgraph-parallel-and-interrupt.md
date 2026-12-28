# ADR 0002: LangGraph with parallel analysis and interrupt-based human review

Status: accepted

## Context
The product flow fans out from contract extraction into financial analysis and risk detection,
joins at verification and loops through human review until evidence is sufficient.

## Decision
One LangGraph run per analysed document. `contract_extraction` fans out to `financial_analysis`
and `risk_detection` (parallel), both join at `verification`. If findings are pending review the run
goes to `human_review`, which calls `interrupt()`. The state is checkpointed in Postgres; the review
endpoint resumes the run with `Command(resume=...)` once nothing is pending, which loops back to
`verification` and then `report`.

## Consequences
* The graph mirrors the product diagram, so it is easy to explain and to test (the test suite
  asserts the node order, including the pause and resume).
* State must be JSON-safe and nodes use their own DB sessions (threads).
* A paused run keeps the document in `needs_review`; the dashboard still shows verified figures.
