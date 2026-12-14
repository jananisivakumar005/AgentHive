from __future__ import annotations

import asyncio

import pytest
from redis.asyncio import Redis

from agenthive.api.container import Container
from agenthive.domain.errors import AppError, ErrorCode, RateLimitedError
from agenthive.security.ratelimit import RateLimiter
from tests.integration.helpers import INTEGRATION

pytestmark = INTEGRATION


async def test_concurrent_hits_never_exceed_limit(container: Container) -> None:
    rl = container.rate_limiter
    results = await asyncio.gather(*[rl.hit("t:k", limit=10, window_seconds=30) for _ in range(50)])
    assert sum(r.allowed for r in results) == 10


async def test_enforce_raises(container: Container) -> None:
    for _ in range(3):
        await container.rate_limiter.enforce("t:e", limit=3, window_seconds=30, fail_closed=True)
    with pytest.raises(RateLimitedError):
        await container.rate_limiter.enforce("t:e", limit=3, window_seconds=30, fail_closed=True)


async def test_backend_down_fail_closed_vs_open(container: Container) -> None:
    dead = RateLimiter(Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2))
    with pytest.raises(AppError) as exc:
        await dead.enforce("t:x", limit=1, window_seconds=1, fail_closed=True)
    assert exc.value.code is ErrorCode.UNAVAILABLE
    await dead.enforce("t:x", limit=1, window_seconds=1, fail_closed=False)  # no raise
