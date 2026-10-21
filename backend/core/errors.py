"""One JSON shape for every response.

Success: {"ok": true,  "data": {...}}
Failure: {"ok": false, "error": {"code": "...", "message": "...", "fields": [...]?}}
Error messages are written for users: no stack traces, SQL, hosts or credentials.
"""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("campusconnect")


class AppError(Exception):
    """An expected error that maps to a clean HTTP response."""

    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code, self.code, self.message = status_code, code, message
        self.fields: list | None = None  # optional per-field messages for validation-style errors


def ok(data: dict) -> dict:
    return {"ok": True, "data": data}


def _error(status: int, code: str, message: str, fields: list | None = None) -> JSONResponse:
    body: dict = {"code": code, "message": message}
    if fields:
        body["fields"] = fields
    return JSONResponse(status_code=status, content={"ok": False, "error": body})


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        return _error(exc.status_code, exc.code, exc.message, exc.fields)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        # Report which fields are wrong and why, but never echo back the submitted values.
        fields = [{"field": ".".join(str(p) for p in e["loc"] if p != "body"), "message": e["msg"].removeprefix("Value error, ")}
                  for e in exc.errors()]
        return _error(422, "validation_error", "Some fields are invalid.", fields)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        messages = {404: "Not found.", 405: "Method not allowed."}
        return _error(exc.status_code, "http_error", messages.get(exc.status_code, "Request failed."))

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception):
        log.error("Unhandled error: %s", type(exc).__name__)  # class name only; details could contain secrets
        return _error(500, "internal_error", "Something went wrong on our side.")
