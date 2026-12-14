"""Shared fixtures.

Integration tests need real PostgreSQL and Redis (no mocks for security-relevant
behaviour). They are skipped unless ``TEST_DATABASE_URL`` and ``TEST_REDIS_URL``
are set — CI provides both as service containers. The test database is wiped
and migrated from scratch once per session, which also exercises the migrations.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from agenthive.api.app import create_app
from agenthive.api.container import Container
from agenthive.config import Settings
from agenthive.db.base import Base
from agenthive.security.keys import generate_pair

ROOT = Path(__file__).resolve().parents[1]
pytest_plugins = ["tests.mcp_fixtures"]
TEST_DB = os.environ.get("TEST_DATABASE_URL")
TEST_REDIS = os.environ.get("TEST_REDIS_URL")


@pytest.fixture(scope="session")
def key_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    d = tmp_path_factory.mktemp("keys")
    generate_pair(d, "jwt")
    generate_pair(d, "mcp_token")
    return d


@pytest.fixture(scope="session")
def settings(key_dir: Path, tmp_path_factory: pytest.TempPathFactory) -> Settings:
    data = tmp_path_factory.mktemp("data")
    return Settings(
        storage_root=data / "uploads",
        artifact_root=data / "artifacts",
        qdrant_path=data / "qdrant",
        mcp_token_private_key_path=key_dir / "mcp_token_private.pem",
        mcp_token_public_key_path=key_dir / "mcp_token_public.pem",
        app_env="ci",
        log_json=True,
        database_url=TEST_DB or "postgresql+asyncpg://unused@localhost/unused",
        redis_url=TEST_REDIS or "redis://localhost:6379/15",
        jwt_private_key_path=key_dir / "jwt_private.pem",
        jwt_public_key_path=key_dir / "jwt_public.pem",
        refresh_cookie_secure=False,  # httpx test client talks plain http
        login_rate_limit=5,
        db_pool_size=5,
    )


@pytest.fixture(scope="session")
def migrated(settings: Settings) -> Iterator[None]:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    cfg.attributes["database_url"] = settings.database_url.get_secret_value()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(scope="session")
async def container(settings: Settings, migrated: None) -> AsyncIterator[Container]:
    c = Container.build(settings)
    yield c
    await c.aclose()


@pytest.fixture(autouse=True)
async def _clean_state(request: pytest.FixtureRequest) -> AsyncIterator[None]:
    """Truncate all tables and flush Redis before each integration test."""
    if "container" not in request.fixturenames:
        yield
        return
    c: Container = request.getfixturevalue("container")
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with c.engine.begin() as conn:
        await conn.execute(sa.text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    await c.redis.flushdb()
    yield


@pytest.fixture
async def client(settings: Settings, container: Container) -> AsyncIterator[AsyncClient]:
    app = create_app(settings, container=container)
    app.state.container = container  # lifespan not run by ASGITransport
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as ac:
        yield ac


@pytest.fixture
async def session(container: Container) -> AsyncIterator[AsyncSession]:
    async with container.sessionmaker() as s:
        yield s
