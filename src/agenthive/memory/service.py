"""Long-term + semantic memory (blueprint §12).

What is stored: a short, PII-redacted summary of *successful, validated*
executions (objective + executive summary) — never raw tool output or agent
messages. Each item is user-scoped in PostgreSQL (``memory_items``) and in
Qdrant (payload ``user_id``, enforced on every query), deduplicated by content
hash and by near-duplicate similarity, and expires after ``memory_ttl_days``.

Short-term memory: the last few objectives of the same session (24h TTL).
"""

from __future__ import annotations

import hashlib
import math
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import sqlalchemy as sa
from qdrant_client import AsyncQdrantClient, models
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agenthive.config import Settings
from agenthive.db.models import MemoryItem, SessionMessage
from agenthive.domain.enums import MemoryKind
from agenthive.guardrails import pii
from agenthive.logging_config import get_logger
from agenthive.memory.embeddings import Embedder, build_embedder

log = get_logger(__name__)

COLLECTION = "exec_summaries"
MIN_SCORE = 0.35
NEAR_DUPLICATE = 0.95
RECENCY_TAU_DAYS = 60.0
SESSION_TTL = timedelta(hours=24)


def _summary(objective: str, report_md: str, limit: int = 900) -> str:
    exec_summary = ""
    if "## Executive summary" in report_md:
        exec_summary = report_md.split("## Executive summary", 1)[1].split("\n## ", 1)[0]
    text = f"Objective: {objective.strip()}\nSummary: {exec_summary.strip()}"
    return text[:limit]


class MemoryService:
    def __init__(
        self,
        settings: Settings,
        sessionmaker: async_sessionmaker[AsyncSession],
        client: AsyncQdrantClient,
        embedder: Embedder,
    ) -> None:
        self.settings = settings
        self._sm = sessionmaker
        self.qdrant = client
        self.embedder = embedder
        self._ready = False

    @classmethod
    def from_settings(
        cls, settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]
    ) -> MemoryService:
        if settings.qdrant_url:
            client = AsyncQdrantClient(url=settings.qdrant_url)
        else:
            settings.qdrant_path.mkdir(parents=True, exist_ok=True)
            client = AsyncQdrantClient(path=str(settings.qdrant_path))
        return cls(
            settings,
            sessionmaker,
            client,
            build_embedder(settings.embedding_backend, settings.embedding_model),
        )

    async def ensure_collection(self) -> None:
        if self._ready:
            return
        if not await self.qdrant.collection_exists(COLLECTION):
            await self.qdrant.create_collection(
                COLLECTION,
                vectors_config=models.VectorParams(
                    size=self.embedder.dim, distance=models.Distance.COSINE
                ),
            )
            await self.qdrant.create_payload_index(
                COLLECTION, "user_id", models.PayloadSchemaType.KEYWORD
            )
        self._ready = True

    @staticmethod
    def _user_filter(user_id: uuid.UUID) -> models.Filter:
        # Access control: every query is scoped to the owner. There is no code path
        # that searches without this filter.
        return models.Filter(
            must=[
                models.FieldCondition(key="user_id", match=models.MatchValue(value=str(user_id))),
                models.FieldCondition(key="expires_at", range=models.Range(gt=time.time())),
            ]
        )

    async def recall(self, user_id: uuid.UUID, query: str, k: int = 3) -> list[str]:
        try:
            await self.ensure_collection()
            [vec] = await self.embedder.embed([query])
            hits = await self.qdrant.query_points(
                COLLECTION,
                query=vec,
                limit=k * 3,
                query_filter=self._user_filter(user_id),
                with_payload=True,
            )
        except Exception as exc:
            log.warning("memory.recall_failed", error=type(exc).__name__)
            return []
        now = time.time()
        ranked = []
        for p in hits.points:
            payload = p.payload or {}
            age_days = (now - float(payload.get("created_at", now))) / 86400
            score = float(p.score) * math.exp(-age_days / RECENCY_TAU_DAYS)
            if float(p.score) >= MIN_SCORE:
                ranked.append((score, str(payload.get("text", ""))))
        ranked.sort(key=lambda t: -t[0])
        return [t for _, t in ranked[:k]]

    async def remember_execution(
        self, user_id: uuid.UUID, execution_id: uuid.UUID, objective: str, report_md: str
    ) -> uuid.UUID | None:
        text = _summary(objective, report_md)
        matches = pii.detect(text)
        if any(m.kind in pii.HIGH_RISK for m in matches):
            log.info("memory.skipped_sensitive")
            return None
        text = pii.redact(text, matches)
        digest = hashlib.sha256(text.encode()).hexdigest()
        try:
            await self.ensure_collection()
            [vec] = await self.embedder.embed([text])
            near = await self.qdrant.query_points(
                COLLECTION, query=vec, limit=1, query_filter=self._user_filter(user_id)
            )
            if near.points and near.points[0].score >= NEAR_DUPLICATE:
                return None
            async with self._sm() as s:
                exists = await s.scalar(
                    sa.select(MemoryItem.id).where(
                        MemoryItem.user_id == user_id, MemoryItem.content_hash == digest
                    )
                )
                if exists:
                    return None
                expires = datetime.now(UTC) + timedelta(days=self.settings.memory_ttl_days)
                point_id = uuid.uuid4()
                item = MemoryItem(
                    user_id=user_id,
                    kind=MemoryKind.EXECUTION_SUMMARY,
                    content_hash=digest,
                    qdrant_point_id=point_id,
                    source_execution_id=execution_id,
                    expires_at=expires,
                )
                s.add(item)
                await s.flush()
                await self.qdrant.upsert(
                    COLLECTION,
                    points=[
                        models.PointStruct(
                            id=str(point_id),
                            vector=vec,
                            payload={
                                "user_id": str(user_id),
                                "memory_item_id": str(item.id),
                                "text": text,
                                "created_at": time.time(),
                                "expires_at": expires.timestamp(),
                                "embedder": self.embedder.name,
                            },
                        )
                    ],
                )
                await s.commit()
                return item.id
        except Exception as exc:
            log.warning("memory.write_failed", error=type(exc).__name__)
            return None

    async def list_items(self, user_id: uuid.UUID) -> list[dict[str, Any]]:
        async with self._sm() as s:
            rows = await s.scalars(
                sa.select(MemoryItem)
                .where(MemoryItem.user_id == user_id)
                .order_by(MemoryItem.created_at.desc())
            )
            items = list(rows)
        texts: dict[str, str] = {}
        ids = [str(r.qdrant_point_id) for r in items if r.qdrant_point_id]
        if ids:
            await self.ensure_collection()
            for p in await self.qdrant.retrieve(COLLECTION, ids=ids, with_payload=True):
                texts[str(p.id)] = str((p.payload or {}).get("text", ""))
        return [
            {
                "id": str(r.id),
                "kind": r.kind.value,
                "created_at": r.created_at,
                "expires_at": r.expires_at,
                "source_execution_id": r.source_execution_id,
                "text": texts.get(str(r.qdrant_point_id), ""),
            }
            for r in items
        ]

    async def delete(self, user_id: uuid.UUID, item_id: uuid.UUID | None = None) -> int:
        """Delete one item or (``item_id=None``) all of a user's memory, in both stores."""
        async with self._sm() as s:
            q = sa.select(MemoryItem).where(MemoryItem.user_id == user_id)
            if item_id is not None:
                q = q.where(MemoryItem.id == item_id)
            rows = list(await s.scalars(q))
            point_ids = [str(r.qdrant_point_id) for r in rows if r.qdrant_point_id]
            if point_ids:
                await self.ensure_collection()
                await self.qdrant.delete(
                    COLLECTION, points_selector=models.PointIdsList(points=point_ids)
                )
            for r in rows:
                await s.delete(r)
            await s.commit()
            return len(rows)

    async def sweep_expired(self) -> int:
        now = datetime.now(UTC)
        async with self._sm() as s:
            rows = list(await s.scalars(sa.select(MemoryItem).where(MemoryItem.expires_at <= now)))
            ids = [str(r.qdrant_point_id) for r in rows if r.qdrant_point_id]
            if ids:
                await self.ensure_collection()
                await self.qdrant.delete(
                    COLLECTION, points_selector=models.PointIdsList(points=ids)
                )
            await s.execute(sa.delete(MemoryItem).where(MemoryItem.expires_at <= now))
            await s.execute(sa.delete(SessionMessage).where(SessionMessage.expires_at <= now))
            await s.commit()
            return len(rows)

    # ------------------------------------------------------- short-term memory
    async def add_session_message(
        self, user_id: uuid.UUID, session_id: uuid.UUID, role: str, content: str
    ) -> None:
        async with self._sm() as s:
            s.add(
                SessionMessage(
                    user_id=user_id,
                    session_id=session_id,
                    role=role,
                    content=pii.redact(content)[:2000],
                    expires_at=datetime.now(UTC) + SESSION_TTL,
                )
            )
            await s.commit()

    async def recent_session(
        self, user_id: uuid.UUID, session_id: uuid.UUID, limit: int = 6
    ) -> list[str]:
        async with self._sm() as s:
            rows = await s.scalars(
                sa.select(SessionMessage)
                .where(
                    SessionMessage.user_id == user_id,
                    SessionMessage.session_id == session_id,
                    SessionMessage.expires_at > datetime.now(UTC),
                )
                .order_by(SessionMessage.created_at.desc())
                .limit(limit)
            )
            return [f"{r.role}: {r.content}" for r in reversed(list(rows))]
