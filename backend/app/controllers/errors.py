"""Errors a controller raises. The views map them to HTTP status codes (`app/views/errors.py`)."""


class NotFound(LookupError):
    """Missing, or owned by another tenant: both get the same answer so ids cannot be probed."""

    def __init__(self, what: str):
        super().__init__(f"{what} not found")


class InvalidInput(ValueError):
    """The request is understood but cannot be processed (bad upload, unreadable PDF)."""


class Gone(LookupError):
    """The row exists but what it points to does not any more."""


class Unavailable(RuntimeError):
    """Something the server should have is missing (a deployment problem, not the caller's)."""


class InvalidCredentials(PermissionError):
    def __init__(self):
        super().__init__("E-mail or password is incorrect")


class NotSignedIn(PermissionError):
    def __init__(self):
        super().__init__("Not signed in")
