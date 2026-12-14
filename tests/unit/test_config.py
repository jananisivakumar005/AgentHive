"""Settings validation that protects first-time setup."""

from __future__ import annotations

import pytest
from pydantic import SecretStr, ValidationError

from agenthive.config import Settings


def test_dsn_with_raw_at_sign_in_password_is_rejected_with_a_clear_message() -> None:
    with pytest.raises(ValidationError, match="reserved character"):
        Settings(database_url=SecretStr("postgresql+asyncpg://app:pa@ss@postgres:5432/agenthive"))


def test_percent_encoded_password_is_accepted() -> None:
    s = Settings(database_url=SecretStr("postgresql+asyncpg://app:pa%40ss@postgres:5432/x"))
    assert "%40" in s.database_url.get_secret_value()


def test_redis_url_with_hash_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(redis_url=SecretStr("redis://:abc#def@redis:6379/0"))
