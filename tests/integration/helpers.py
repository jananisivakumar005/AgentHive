from __future__ import annotations

import os

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from agenthive.domain.enums import Role
from agenthive.services.user_service import UserService

PASSWORD = "Correct-Horse-9-battery"

requires_services = pytest.mark.skipif(
    not (os.environ.get("TEST_DATABASE_URL") and os.environ.get("TEST_REDIS_URL")),
    reason="TEST_DATABASE_URL / TEST_REDIS_URL not set",
)
INTEGRATION = [pytest.mark.integration, requires_services]


async def make_user(
    session: AsyncSession, email: str, role: Role = Role.ANALYST, password: str = PASSWORD
) -> None:
    await UserService(session).create(email=email, password=password, role=role, actor_user_id=None)


async def login(client: AsyncClient, email: str, password: str = PASSWORD) -> str:
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    token: str = r.json()["access_token"]
    return token


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
