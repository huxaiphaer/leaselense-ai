"""Controller errors -> HTTP status codes, with the usual {"detail": ...} body."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.controllers.errors import Gone, InvalidCredentials, InvalidInput, NotFound, NotSignedIn, Unavailable

STATUS = {
    NotFound: 404,
    InvalidInput: 422,
    Gone: 410,
    InvalidCredentials: 401,
    NotSignedIn: 401,
    Unavailable: 500,
}


def register_error_handlers(app: FastAPI) -> None:
    for error, code in STATUS.items():

        async def handler(_: Request, exc: Exception, code: int = code) -> JSONResponse:
            return JSONResponse({"detail": str(exc)}, status_code=code)

        app.add_exception_handler(error, handler)
