"""Health, middleware and error-envelope behaviour on the real app."""

from __future__ import annotations

import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from httpx import AsyncClient

from agenthive.api.container import Container
from agenthive.db.base import Base
from tests.integration.helpers import INTEGRATION

pytestmark = INTEGRATION


async def test_health_live_and_ready(client: AsyncClient) -> None:
    assert (await client.get("/health/live")).json()["status"] == "ok"
    r = await client.get("/health/ready")
    assert r.status_code == 200
    assert r.json()["checks"] == {"database": "ok", "redis": "ok"}


async def test_correlation_id_echoed_or_generated(client: AsyncClient) -> None:
    r = await client.get("/health/live", headers={"X-Request-ID": "req-12345678"})
    assert r.headers["x-request-id"] == "req-12345678"
    # Malformed IDs (log-injection attempt) are replaced, not echoed.
    r = await client.get("/health/live", headers={"X-Request-ID": "bad\u0000id"})
    assert r.headers["x-request-id"] != "bad\u0000id" and len(r.headers["x-request-id"]) == 32


async def test_security_headers_present(client: AsyncClient) -> None:
    r = await client.get("/health/live")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store"


async def test_problem_json_for_unknown_route(client: AsyncClient) -> None:
    r = await client.get("/api/v1/does-not-exist")
    assert r.status_code == 404
    body = r.json()
    assert body["code"] == "NOT_FOUND" and body["correlation_id"] == r.headers["x-request-id"]


async def test_oversized_body_rejected(client: AsyncClient) -> None:
    payload = "x" * 2_000_000
    r = await client.post(
        "/api/v1/auth/login", content=payload, headers={"content-type": "application/json"}
    )
    assert r.status_code == 413
    assert r.json()["code"] == "PAYLOAD_TOO_LARGE"


async def test_models_match_migrations(container: Container) -> None:
    """Guards against model changes without a migration."""
    async with container.engine.connect() as conn:
        diff = await conn.run_sync(
            lambda sync_conn: compare_metadata(MigrationContext.configure(sync_conn), Base.metadata)
        )
    assert diff == []


async def test_job_status_check_constraint_enforced(container: Container) -> None:
    async with container.engine.connect() as conn:
        row = await conn.execute(
            sa.text(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conname = 'ck_jobs_job_status'"
            )
        )
        assert "dead_letter" in row.scalar_one()
