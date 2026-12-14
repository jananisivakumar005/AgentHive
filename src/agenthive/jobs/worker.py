"""Worker process: claims jobs, runs executions, heartbeats leases, shuts down cleanly.

python -m agenthive.jobs.worker
"""

from __future__ import annotations

import asyncio
import contextlib
import signal
import socket
import uuid

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from redis.asyncio import Redis

from agenthive.config import Settings, get_settings
from agenthive.db.session import create_engine, create_sessionmaker
from agenthive.domain.enums import ExecutionStatus
from agenthive.domain.errors import AppError, ErrorCode
from agenthive.execution.events import EventPublisher
from agenthive.execution.recorder import ExecutionRecorder
from agenthive.jobs.queue import ClaimedJob, JobQueue
from agenthive.jobs.runner import ExecutionRunner
from agenthive.llm.client import build_llm_client
from agenthive.logging_config import configure_logging, get_logger
from agenthive.telemetry import setup_telemetry, span

log = get_logger("agenthive.worker")


def checkpoint_dsn(settings: Settings) -> str:
    """psycopg DSN for the checkpointer, isolated in the ``langgraph`` schema."""
    url = settings.database_url.get_secret_value().replace(
        "postgresql+asyncpg://", "postgresql://", 1
    )
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}options=-csearch_path%3Dlanggraph"


class Worker:
    def __init__(self, runner: ExecutionRunner, queue: JobQueue, settings: Settings) -> None:
        self.runner = runner
        self.queue = queue
        self.settings = settings
        self.worker_id = f"{socket.gethostname()}:{uuid.uuid4().hex[:8]}"
        self._stop = asyncio.Event()
        self._sem = asyncio.Semaphore(settings.worker_concurrency)
        self._tasks: set[asyncio.Task[None]] = set()
        self.recorder = ExecutionRecorder(runner.sessionmaker)
        self.events = EventPublisher(runner.redis)

    def stop(self) -> None:
        self._stop.set()

    async def run_forever(self) -> None:
        log.info(
            "worker.started", worker_id=self.worker_id, concurrency=self.settings.worker_concurrency
        )
        while not self._stop.is_set():
            await self._sem.acquire()
            job = await self.queue.claim(self.worker_id, self.settings.job_lease_seconds)
            if job is None:
                self._sem.release()
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._stop.wait(), self.settings.worker_poll_interval_s)
                continue
            task = asyncio.create_task(self._process(job))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        if self._tasks:
            log.info("worker.draining", in_flight=len(self._tasks))
            await asyncio.gather(*self._tasks, return_exceptions=True)

    async def process_one(self) -> bool:
        """Claim and fully process a single job (used by tests and the CLI)."""
        job = await self.queue.claim(self.worker_id, self.settings.job_lease_seconds)
        if job is None:
            return False
        await self._sem.acquire()
        await self._process(job)
        return True

    async def _heartbeat(self, job: ClaimedJob) -> None:
        interval = max(5, self.settings.job_lease_seconds // 3)
        while True:
            await asyncio.sleep(interval)
            await self.queue.heartbeat(job.id, self.worker_id, self.settings.job_lease_seconds)

    async def _process(self, job: ClaimedJob) -> None:
        hb = asyncio.create_task(self._heartbeat(job))
        log.info(
            "job.start",
            job_id=str(job.id),
            execution_id=str(job.execution_id),
            kind=job.kind.value,
            attempt=job.attempts,
        )
        try:
            with span(
                "execution",
                execution_id=str(job.execution_id),
                job_kind=job.kind.value,
                attempt=job.attempts,
            ):
                outcome = await self.runner.run(job)
            await self.queue.complete(job.id)
            log.info("job.done", job_id=str(job.id), status=outcome.status, outcome=outcome.outcome)
        except AppError as exc:
            status = await self.queue.fail(
                job, {"code": exc.code.value, "message": exc.detail}, retryable=exc.retryable
            )
            if status.value in ("failed", "dead_letter"):
                await self._mark_failed(job, exc.code.value, exc.detail)
        except Exception as exc:
            log.exception("job.crashed", job_id=str(job.id))
            status = await self.queue.fail(
                job,
                {"code": ErrorCode.INTERNAL.value, "message": type(exc).__name__},
                retryable=True,
            )
            if status.value == "dead_letter":
                await self._mark_failed(
                    job, ErrorCode.INTERNAL.value, "execution crashed repeatedly"
                )
        finally:
            hb.cancel()
            self._sem.release()

    async def _mark_failed(self, job: ClaimedJob, code: str, message: str) -> None:
        await self.recorder.set_status(
            job.execution_id, ExecutionStatus.FAILED, error={"code": code, "message": message[:500]}
        )
        await self.events.publish(job.execution_id, "completed", outcome="failed")


async def build_worker(settings: Settings, saver: AsyncPostgresSaver) -> Worker:
    from agenthive.wiring import build_runtime_services

    engine = create_engine(settings)
    sm = create_sessionmaker(engine)
    redis = Redis.from_url(settings.redis_url.get_secret_value())
    services = await build_runtime_services(settings, sm, redis)
    runner = ExecutionRunner(
        settings=settings,
        sessionmaker=sm,
        redis=redis,
        llm=build_llm_client(settings),
        tools=services.tools,
        checkpointer=saver,
        memory=services.memory,
        routing=services.routing,
        output_guard=services.output_guard,
    )
    return Worker(runner, JobQueue(sm), settings)


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, json=settings.log_json)
    setup_telemetry(settings, "agenthive-worker")
    async with AsyncPostgresSaver.from_conn_string(checkpoint_dsn(settings)) as saver:
        await saver.setup()
        worker = await build_worker(settings, saver)
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            with contextlib.suppress(NotImplementedError):  # Windows
                loop.add_signal_handler(sig, worker.stop)
        await worker.run_forever()


if __name__ == "__main__":
    asyncio.run(main())


def run() -> None:
    """Console-script entrypoint (``agenthive-worker``)."""
    asyncio.run(main())
