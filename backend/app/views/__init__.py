"""VIEW layer: the HTTP API. One FastAPI router per resource.

A view reads the request (path, query, body, cookie, uploaded file), calls one controller function
and returns its result. No SQL and no business logic here; controller errors become status codes in
`errors.py`. The React app in `frontend/` renders these responses for people.
"""
