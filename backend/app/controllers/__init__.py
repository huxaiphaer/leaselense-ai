"""CONTROLLER layer: the logic behind each endpoint, one module per resource.

A controller runs the database queries (always filtered on the tenant), does the calculations and
returns the response schema. It knows nothing about HTTP: it raises the errors in `errors.py` and
the views turn them into status codes. Long-running work is delegated to `services/` and `agents/`.
"""
