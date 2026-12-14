from __future__ import annotations

import pytest

from agenthive.config import Settings
from agenthive.domain.errors import AppError, ErrorCode, RateLimitedError
from agenthive.logging_config import REDACTED, redact_processor

JWT = "eyJhbGciOiJFZERTQSJ9.eyJzdWIiOiIxMjMifQ.c2lnbmF0dXJlc2lnbmF0dXJl"


def test_sensitive_keys_redacted() -> None:
    out = redact_processor(
        None,
        "info",
        {
            "event": "x",
            "password": "hunter2",
            "api_key": "abc",
            "Authorization": "Bearer z",
            "user": "ana",
        },
    )
    assert out["password"] == out["api_key"] == out["Authorization"] == REDACTED
    assert out["user"] == "ana"


def test_nested_and_embedded_secrets_redacted() -> None:
    out = redact_processor(
        None,
        "info",
        {
            "event": f"token was {JWT}",
            "headers": {"cookie": "as_refresh=abc", "accept": "json"},
            "dsn": "postgresql://u:p@h/db",
            "url": "redis://user:s3cret@redis:6379/0",
            "items": [{"secret": "x"}, JWT],
        },
    )
    assert JWT not in out["event"]
    assert out["headers"] == {"cookie": REDACTED, "accept": "json"}
    assert out["dsn"] == REDACTED
    assert "s3cret" not in out["url"] and out["url"].startswith("redis://user:")
    assert out["items"] == [{"secret": REDACTED}, REDACTED]


def test_deep_structures_truncated_not_crashing() -> None:
    deep: dict[str, object] = {}
    cur = deep
    for _ in range(20):
        nxt: dict[str, object] = {}
        cur["k"] = nxt
        cur = nxt
    redact_processor(None, "info", {"event": "x", "deep": deep})


@pytest.mark.parametrize(
    ("code", "status", "retryable"),
    [
        (ErrorCode.VALIDATION, 422, False),
        (ErrorCode.FORBIDDEN, 403, False),
        (ErrorCode.TIMEOUT, 504, True),
        (ErrorCode.UNAVAILABLE, 503, True),
        (ErrorCode.RATE_LIMITED, 429, True),
        (ErrorCode.LOOP_DETECTED, 508, False),
    ],
)
def test_error_classification(code: ErrorCode, status: int, retryable: bool) -> None:
    err = AppError(code, "x")
    assert err.http_status == status and err.retryable is retryable


def test_every_error_code_has_http_status() -> None:
    for code in ErrorCode:
        assert AppError(code, "x").http_status >= 400


def test_rate_limited_sets_retry_after() -> None:
    assert RateLimitedError(7).headers == {"Retry-After": "7"}


def test_secrets_not_in_settings_repr() -> None:
    s = Settings(database_url="postgresql+asyncpg://u:topsecret@h/db")
    assert "topsecret" not in repr(s)


def test_invalid_log_level_rejected() -> None:
    with pytest.raises(ValueError):
        Settings(log_level="loud")
