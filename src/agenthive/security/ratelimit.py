"""Redis fixed-window rate limiter.

An atomic Lua script increments the counter and sets its expiry in one round
trip, so concurrent requests cannot race past the limit.

Failure policy is explicit per call site: security-sensitive limits (login)
*fail closed* when Redis is unreachable; general API limits *fail open* with a
warning, trading a brief loss of throttling for availability.
"""

from __future__ import annotations

from dataclasses import dataclass

from redis.asyncio import Redis
from redis.exceptions import RedisError

from agenthive.domain.errors import AppError, ErrorCode, RateLimitedError
from agenthive.logging_config import get_logger

log = get_logger(__name__)

_SCRIPT = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
  redis.call('EXPIRE', KEYS[1], ARGV[1])
end
local ttl = redis.call('TTL', KEYS[1])
return {current, ttl}
"""


@dataclass(frozen=True, slots=True)
class RateLimitResult:
    allowed: bool
    count: int
    retry_after: int


class RateLimiter:
    def __init__(self, redis: Redis, *, prefix: str = "rl") -> None:
        self._redis = redis
        self._prefix = prefix
        self._script = redis.register_script(_SCRIPT)

    async def hit(self, key: str, *, limit: int, window_seconds: int) -> RateLimitResult:
        count, ttl = await self._script(keys=[f"{self._prefix}:{key}"], args=[window_seconds])
        count, ttl = int(count), int(ttl)
        return RateLimitResult(allowed=count <= limit, count=count, retry_after=max(ttl, 1))

    async def enforce(
        self, key: str, *, limit: int, window_seconds: int, fail_closed: bool
    ) -> None:
        try:
            result = await self.hit(key, limit=limit, window_seconds=window_seconds)
        except RedisError as exc:
            if fail_closed:
                log.error(
                    "ratelimit.backend_unavailable",
                    key_prefix=key.split(":", maxsplit=1)[0],
                    policy="fail_closed",
                )
                raise AppError(ErrorCode.UNAVAILABLE, "Service temporarily unavailable") from exc
            log.warning(
                "ratelimit.backend_unavailable",
                key_prefix=key.split(":", maxsplit=1)[0],
                policy="fail_open",
            )
            return
        if not result.allowed:
            raise RateLimitedError(result.retry_after)
