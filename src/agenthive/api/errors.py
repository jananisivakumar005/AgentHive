"""RFC 9457 problem+json error responses.

Clients always get ``{type, title, status, code, detail, correlation_id}``.
Unexpected exceptions are logged with a stack trace server-side and returned as
a generic 500 — no internals leak to clients.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from agenthive.domain.errors import AppError, ErrorCode
from agenthive.logging_config import get_logger

log = get_logger(__name__)

PROBLEM_JSON = "application/problem+json"

_STATUS_TO_CODE = {
    400: ErrorCode.VALIDATION,
    401: ErrorCode.UNAUTHENTICATED,
    403: ErrorCode.FORBIDDEN,
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.VALIDATION,
    409: ErrorCode.CONFLICT,
    413: ErrorCode.PAYLOAD_TOO_LARGE,
    422: ErrorCode.VALIDATION,
    429: ErrorCode.RATE_LIMITED,
}


def _problem(
    request: Request,
    status: int,
    code: ErrorCode,
    title: str,
    detail: str,
    *,
    extra: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": "about:blank",
        "title": title,
        "status": status,
        "code": code.value,
        "detail": detail,
        "correlation_id": getattr(request.state, "correlation_id", None),
    }
    if extra:
        body.update(extra)
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON, headers=headers)


async def _app_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):  # handler registered for this type only
        raise exc
    if exc.http_status >= 500:
        log.error("app_error", code=exc.code.value, detail=exc.detail)
    return _problem(
        request,
        exc.http_status,
        exc.code,
        exc.code.value.replace("_", " ").title(),
        exc.detail,
        extra=exc.extra or None,
        headers=exc.headers or None,
    )


async def _validation_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):  # handler registered for this type only
        raise exc
    # Strip the submitted input values: they may contain passwords.
    errors = [
        {"loc": list(e.get("loc", ())), "msg": e.get("msg"), "type": e.get("type")}
        for e in exc.errors()
    ]
    return _problem(
        request,
        422,
        ErrorCode.VALIDATION,
        "Validation Error",
        "Request validation failed",
        extra={"errors": errors},
    )


async def _http_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):  # handler registered for this type only
        raise exc
    code = _STATUS_TO_CODE.get(exc.status_code, ErrorCode.INTERNAL)
    return _problem(
        request,
        exc.status_code,
        code,
        code.value.replace("_", " ").title(),
        str(exc.detail),
        headers=dict(exc.headers) if exc.headers else None,
    )


async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
    log.exception("unhandled_exception", exc_type=type(exc).__name__)
    return _problem(
        request, 500, ErrorCode.INTERNAL, "Internal Server Error", "An unexpected error occurred"
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(Exception, _unhandled)
