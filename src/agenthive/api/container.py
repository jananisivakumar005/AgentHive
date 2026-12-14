"""Process-wide dependencies, built once in the app lifespan.

A plain dataclass instead of a DI framework: explicit, typed, and trivial to
replace in tests (blueprint §6.2).
"""

from __future__ import annotations

from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from agenthive.config import Settings
from agenthive.db.session import create_engine, create_sessionmaker
from agenthive.memory.service import MemoryService
from agenthive.security.keys import load_private_key, load_public_key
from agenthive.security.ratelimit import RateLimiter
from agenthive.security.tokens import TokenService


@dataclass(slots=True)
class Container:
    settings: Settings
    engine: AsyncEngine
    sessionmaker: async_sessionmaker[AsyncSession]
    redis: Redis
    tokens: TokenService
    rate_limiter: RateLimiter
    _memory: MemoryService | None = None

    def memory(self) -> MemoryService:
        """Lazily created: needs Qdrant (QDRANT_URL) when API and worker both run."""
        if self._memory is None:
            self._memory = MemoryService.from_settings(self.settings, self.sessionmaker)
        return self._memory

    @classmethod
    def build(cls, settings: Settings) -> Container:
        engine = create_engine(settings)
        redis = Redis.from_url(
            settings.redis_url.get_secret_value(), socket_timeout=2.0, socket_connect_timeout=2.0
        )
        tokens = TokenService(
            load_private_key(settings.jwt_private_key_path),
            load_public_key(settings.jwt_public_key_path),
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            access_ttl_seconds=settings.access_token_ttl_seconds,
        )
        return cls(
            settings=settings,
            engine=engine,
            sessionmaker=create_sessionmaker(engine),
            redis=redis,
            tokens=tokens,
            rate_limiter=RateLimiter(redis),
        )

    async def aclose(self) -> None:
        if self._memory is not None:
            await self._memory.qdrant.close()
        await self.redis.aclose()
        await self.engine.dispose()
