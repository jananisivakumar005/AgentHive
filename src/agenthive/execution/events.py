"""Execution event stream (Redis Streams).

Streams (not plain pub/sub) so a dashboard that reconnects can replay from its
last event ID. Events are concise, user-facing progress records — plans, tool
calls, verdicts — never model reasoning.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import RedisError

from agenthive.logging_config import get_logger

log = get_logger(__name__)

STREAM_MAXLEN = 2000
STREAM_TTL_S = 7 * 24 * 3600


def stream_key(execution_id: uuid.UUID | str) -> str:
    return f"exec:{execution_id}:events"


class EventPublisher:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def publish(self, execution_id: uuid.UUID, type_: str, **data: Any) -> None:
        event = {"type": type_, "ts": datetime.now(UTC).isoformat(), "data": data}
        key = stream_key(execution_id)
        try:
            await self._redis.xadd(
                key, {"e": json.dumps(event, default=str)}, maxlen=STREAM_MAXLEN, approximate=True
            )
            await self._redis.expire(key, STREAM_TTL_S)
        except RedisError:
            # Events are a UX channel; the DB remains the source of truth.
            log.warning("events.publish_failed", type=type_)

    async def read(
        self, execution_id: uuid.UUID, last_id: str = "0", block_ms: int = 15000, count: int = 100
    ) -> list[tuple[str, dict[str, Any]]]:
        res = await self._redis.xread(
            {stream_key(execution_id): last_id}, count=count, block=block_ms
        )
        out: list[tuple[str, dict[str, Any]]] = []
        streams: list[Any] = list(res or [])
        for _key, entries in streams:
            for eid, fields in entries:
                eid_s = eid.decode() if isinstance(eid, bytes) else eid
                raw = fields.get(b"e") or fields.get("e")
                out.append((eid_s, json.loads(raw)))
        return out


class NullPublisher(EventPublisher):
    """For unit tests that don't need Redis."""

    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    async def publish(self, execution_id: uuid.UUID, type_: str, **data: Any) -> None:
        self.events.append((type_, data))
