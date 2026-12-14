"""Error taxonomy (blueprint §14.6 / §23).

Every error the platform raises deliberately is an ``AppError`` with a stable
``ErrorCode`` and an explicit ``retryable`` flag, so retry logic never has to
guess from exception types or message strings.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    VALIDATION = "VALIDATION"
    UNAUTHENTICATED = "UNAUTHENTICATED"
    FORBIDDEN = "FORBIDDEN"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    RATE_LIMITED = "RATE_LIMITED"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    TIMEOUT = "TIMEOUT"
    UNAVAILABLE = "UNAVAILABLE"
    BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
    LOOP_DETECTED = "LOOP_DETECTED"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    INTERNAL = "INTERNAL"


_HTTP_STATUS: dict[ErrorCode, int] = {
    ErrorCode.VALIDATION: 422,
    ErrorCode.UNAUTHENTICATED: 401,
    ErrorCode.FORBIDDEN: 403,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.CONFLICT: 409,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.PAYLOAD_TOO_LARGE: 413,
    ErrorCode.TIMEOUT: 504,
    ErrorCode.UNAVAILABLE: 503,
    ErrorCode.BUDGET_EXCEEDED: 402,
    ErrorCode.LOOP_DETECTED: 508,
    ErrorCode.PROVIDER_ERROR: 502,
    ErrorCode.INTERNAL: 500,
}

_RETRYABLE = {
    ErrorCode.TIMEOUT,
    ErrorCode.UNAVAILABLE,
    ErrorCode.RATE_LIMITED,
    ErrorCode.PROVIDER_ERROR,
}


class AppError(Exception):
    """Base class for expected, classified failures."""

    def __init__(
        self,
        code: ErrorCode,
        detail: str,
        *,
        retryable: bool | None = None,
        extra: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.retryable = code in _RETRYABLE if retryable is None else retryable
        self.extra = extra or {}
        self.headers = headers or {}

    @property
    def http_status(self) -> int:
        return _HTTP_STATUS[self.code]


class AuthError(AppError):
    def __init__(self, detail: str = "Invalid or expired credentials") -> None:
        super().__init__(ErrorCode.UNAUTHENTICATED, detail, headers={"WWW-Authenticate": "Bearer"})


class ForbiddenError(AppError):
    def __init__(self, detail: str = "You do not have permission for this action") -> None:
        super().__init__(ErrorCode.FORBIDDEN, detail)


class NotFoundError(AppError):
    def __init__(self, detail: str = "Resource not found") -> None:
        super().__init__(ErrorCode.NOT_FOUND, detail)


class ConflictError(AppError):
    def __init__(self, detail: str) -> None:
        super().__init__(ErrorCode.CONFLICT, detail)


class RateLimitedError(AppError):
    def __init__(self, retry_after: int) -> None:
        super().__init__(
            ErrorCode.RATE_LIMITED,
            "Too many requests",
            extra={"retry_after": retry_after},
            headers={"Retry-After": str(retry_after)},
        )
