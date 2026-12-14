"""Durable PostgreSQL job queue (blueprint A.6).

* Claim: ``FOR UPDATE SKIP LOCKED`` so N workers never take the same job.
* Lease: ``locked_until``; a worker heartbeats while running. If it dies, the
  lease expires and another worker reclaims the job (graph resumes from its
  last checkpoint).
* Failure: retryable errors are re-queued with exponential backoff; after
  ``max_attempts`` the job moves to ``dead_letter`` (visible on the dashboard,
  re-queueable by an admin).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agenthive.db.models import Job
from agenthive.domain.enums import JobKind, JobStatus
from agenthive.logging_config import get_logger

log = get_logger(__name__)

_CLAIM = sa.text("""
UPDATE jobs SET status = 'running', locked_by = :worker,
       locked_until = now() + make_interval(secs => :lease),
       attempts = attempts + 1, updated_at = now()
WHERE id = (
    SELECT id FROM jobs
    WHERE (status = 'queued' AND run_after <= now())
       OR (status = 'running' AND locked_until < now() AND attempts < max_attempts)
    ORDER BY run_after
    LIMIT 1
    FOR UPDATE SKIP LOCKED)
RETURNING id, execution_id, kind, payload, attempts, max_attempts
""")

_SWEEP_DEAD = sa.text("""
UPDATE jobs SET status = 'dead_letter', updated_at = now(),
       last_error = coalesce(last_error, '{}'::jsonb)
                    || '{"reason": "lease expired at max attempts"}'
WHERE status = 'running' AND locked_until < now() AND attempts >= max_attempts
RETURNING id, execution_id
""")


@dataclass(frozen=True, slots=True)
class ClaimedJob:
    id: uuid.UUID
    execution_id: uuid.UUID
    kind: JobKind
    payload: dict[str, Any]
    attempts: int
    max_attempts: int


def enqueue(
    session: AsyncSession,
    execution_id: uuid.UUID,
    kind: JobKind,
    payload: dict[str, Any] | None = None,
    *,
    max_attempts: int = 3,
) -> Job:
    """Add a job to the caller's unit of work (committed with the execution row)."""
    job = Job(
        execution_id=execution_id, kind=kind, payload=payload or {}, max_attempts=max_attempts
    )
    session.add(job)
    return job


class JobQueue:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sm = sessionmaker

    async def claim(self, worker_id: str, lease_s: int) -> ClaimedJob | None:
        async with self._sm() as s:
            dead = (await s.execute(_SWEEP_DEAD)).all()
            for dead_row in dead:
                log.error("job.dead_letter", job_id=str(dead_row.id), reason="lease_expired")
            row = (await s.execute(_CLAIM, {"worker": worker_id, "lease": lease_s})).first()
            await s.commit()
        if row is None:
            return None
        return ClaimedJob(
            id=row.id,
            execution_id=row.execution_id,
            kind=JobKind(row.kind),
            payload=row.payload or {},
            attempts=row.attempts,
            max_attempts=row.max_attempts,
        )

    async def heartbeat(self, job_id: uuid.UUID, worker_id: str, lease_s: int) -> bool:
        async with self._sm() as s:
            res = await s.execute(
                sa.text(
                    "UPDATE jobs SET locked_until = now() + make_interval(secs => :lease) "
                    "WHERE id = :id AND locked_by = :w AND status = 'running'"
                ),
                {"lease": lease_s, "id": job_id, "w": worker_id},
            )
            await s.commit()
            return bool(res.rowcount)  # type: ignore[attr-defined]

    async def complete(self, job_id: uuid.UUID) -> None:
        await self._set(job_id, status=JobStatus.SUCCEEDED, locked_until=None)

    async def fail(self, job: ClaimedJob, error: dict[str, Any], *, retryable: bool) -> JobStatus:
        if retryable and job.attempts < job.max_attempts:
            delay = min(300, 5 * 2 ** (job.attempts - 1))
            async with self._sm() as s:
                await s.execute(
                    sa.text(
                        "UPDATE jobs SET status='queued', locked_by=NULL, locked_until=NULL, "
                        "run_after = now() + make_interval(secs => :d), last_error = "
                        "CAST(:e AS jsonb), updated_at = now() WHERE id = :id"
                    ),
                    {"d": delay, "e": _json(error), "id": job.id},
                )
                await s.commit()
            return JobStatus.QUEUED
        status = JobStatus.DEAD_LETTER if retryable else JobStatus.FAILED
        await self._set(job.id, status=status, last_error=error, locked_until=None)
        if status is JobStatus.DEAD_LETTER:
            log.error("job.dead_letter", job_id=str(job.id), error=error.get("code"))
        return status

    async def requeue(self, job_id: uuid.UUID) -> bool:
        async with self._sm() as s:
            res = await s.execute(
                sa.update(Job)
                .where(Job.id == job_id, Job.status.in_([JobStatus.DEAD_LETTER, JobStatus.FAILED]))
                .values(
                    status=JobStatus.QUEUED,
                    attempts=0,
                    run_after=sa.func.now(),
                    locked_by=None,
                    locked_until=None,
                )
            )
            await s.commit()
            return bool(res.rowcount)  # type: ignore[attr-defined]

    async def _set(self, job_id: uuid.UUID, **values: Any) -> None:
        async with self._sm() as s:
            await s.execute(sa.update(Job).where(Job.id == job_id).values(**values))
            await s.commit()


def _json(value: Any) -> str:
    import json

    return json.dumps(value, default=str)
