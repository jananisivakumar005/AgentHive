"""Liveness and readiness probes.

* ``/health/live``  — process is up (no dependencies; used for restarts).
* ``/health/ready`` — dependencies reachable (used for load-balancer routing).
  MCP server reachability is added to readiness in Phase 4.
"""

from __future__ import annotations

import asyncio

import sqlalchemy as sa
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from agenthive import __version__
from agenthive.api.deps import ContainerDep
from agenthive.logging_config import get_logger

router = APIRouter(prefix="/health", tags=["health"])
log = get_logger(__name__)

_CHECK_TIMEOUT_S = 2.0


@router.get("/live")
async def live() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@router.get("/ready")
async def ready(container: ContainerDep) -> JSONResponse:
    async def db() -> None:
        async with container.engine.connect() as conn:
            await conn.execute(sa.text("SELECT 1"))

    async def redis() -> None:
        await container.redis.ping()

    checks: dict[str, str] = {}
    for name, fn in (("database", db), ("redis", redis)):
        try:
            await asyncio.wait_for(fn(), timeout=_CHECK_TIMEOUT_S)
            checks[name] = "ok"
        except Exception as exc:
            log.warning("health.check_failed", check=name, error=type(exc).__name__)
            checks[name] = "unavailable"
    healthy = all(v == "ok" for v in checks.values())
    return JSONResponse(
        {"status": "ok" if healthy else "degraded", "checks": checks},
        status_code=200 if healthy else 503,
    )
