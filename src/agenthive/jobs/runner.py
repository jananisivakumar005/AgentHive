"""Runs one execution job through the LangGraph graph with Postgres checkpointing."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Any, cast

import sqlalchemy as sa
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agenthive.config import Settings
from agenthive.db.models import Execution, UploadedFile, User
from agenthive.domain.enums import ExecutionStatus, JobKind
from agenthive.domain.errors import AppError, ErrorCode
from agenthive.execution.events import EventPublisher
from agenthive.execution.recorder import ExecutionRecorder
from agenthive.graph.builder import build_graph
from agenthive.graph.context import RunContext
from agenthive.jobs.queue import ClaimedJob
from agenthive.llm.client import Budget, LLMClient
from agenthive.logging_config import get_logger
from agenthive.reporting.store import ReportStore
from agenthive.tools.gateway import ToolGateway

log = get_logger(__name__)


def cancel_key(execution_id: uuid.UUID | str) -> str:
    return f"cancel:{execution_id}"


@dataclass(frozen=True, slots=True)
class RunOutcome:
    status: str  # completed | interrupted
    outcome: str | None


@dataclass
class ExecutionRunner:
    settings: Settings
    sessionmaker: async_sessionmaker[AsyncSession]
    redis: Redis
    llm: LLMClient
    tools: ToolGateway
    checkpointer: BaseCheckpointSaver[Any]
    memory: Any = None
    routing: Any = None
    output_guard: Any = None

    def __post_init__(self) -> None:
        self.recorder = ExecutionRecorder(self.sessionmaker)
        self.events = EventPublisher(self.redis)
        self.reports = ReportStore(self.sessionmaker, self.settings.artifact_root)
        self.graph = build_graph().compile(checkpointer=self.checkpointer)

    async def _load(self, execution_id: uuid.UUID) -> tuple[Execution, User, list[dict[str, Any]]]:
        async with self.sessionmaker() as s:
            exe = await s.get(Execution, execution_id)
            if exe is None:
                raise AppError(
                    ErrorCode.NOT_FOUND, f"execution {execution_id} not found", retryable=False
                )
            user = await s.get(User, exe.user_id)
            if user is None or not user.active:
                raise AppError(ErrorCode.FORBIDDEN, "owner inactive", retryable=False)
            files: list[dict[str, Any]] = []
            if exe.file_ids:
                ids = [uuid.UUID(f) for f in exe.file_ids]
                rows = await s.scalars(
                    sa.select(UploadedFile).where(
                        UploadedFile.id.in_(ids), UploadedFile.user_id == exe.user_id
                    )
                )
                files = [
                    {"id": str(r.id), "filename": r.filename, "mime": r.mime, "size": r.size_bytes}
                    for r in rows
                ]
            return exe, user, files

    def build_context(self, exe: Execution, user: User, files: list[dict[str, Any]]) -> RunContext:
        budget_overrides = exe.budget or {}

        async def cancelled() -> bool:
            return bool(await self.redis.exists(cancel_key(exe.id)))

        budget = Budget(
            max_tokens=int(budget_overrides.get("max_tokens", self.settings.budget_max_tokens)),
            max_cost_usd=float(
                budget_overrides.get("max_cost_usd", self.settings.budget_max_cost_usd)
            ),
            used_tokens=exe.tokens_in + exe.tokens_out,
            used_cost_usd=float(exe.est_cost_usd),
        )
        return RunContext(
            settings=self.settings,
            execution_id=exe.id,
            user_id=user.id,
            role=user.role,
            llm=self.llm,
            tools=self.tools,
            recorder=self.recorder,
            events=self.events,
            budget=budget,
            cancel_requested=cancelled,
            files=files,
            memory=self.memory,
            routing=self.routing,
            output_guard=self.output_guard,
            report_store=self.reports,
            options=exe.options or {},
        )

    async def run(self, job: ClaimedJob) -> RunOutcome:
        exe, user, files = await self._load(job.execution_id)
        if exe.status in (
            ExecutionStatus.SUCCEEDED,
            ExecutionStatus.FAILED,
            ExecutionStatus.CANCELLED,
            ExecutionStatus.PARTIAL,
        ):
            return RunOutcome("completed", exe.status.value)  # idempotent re-delivery
        ctx = self.build_context(exe, user, files)
        config: dict[str, Any] = {
            "configurable": {"thread_id": str(exe.id), "ctx": ctx},
            "recursion_limit": self.settings.graph_recursion_limit,
        }
        snapshot = await self.graph.aget_state(config)  # type: ignore[arg-type]
        graph_input: Any
        if job.kind is JobKind.RESUME:
            graph_input = Command(resume=job.payload)
        elif snapshot.next:
            log.info(
                "execution.resume_from_checkpoint",
                execution_id=str(exe.id),
                next=list(snapshot.next),
            )
            graph_input = None
        else:
            graph_input = {
                "execution_id": str(exe.id),
                "user_id": str(user.id),
                "role": user.role.value,
                "objective": exe.objective,
                "file_ids": exe.file_ids or [],
                "deliver_to": (exe.options or {}).get("deliver_to"),
                "started_at": time.time(),
                "replans": 0,
                "handoffs": 0,
                "tool_calls": 0,
                "report_revisions": 0,
                "pending_approval": None,
                "report": None,
                "outcome": None,
                "current": None,
                "plan": None,
                "arm": None,
            }
        await self.graph.ainvoke(graph_input, cast(Any, config))
        after = await self.graph.aget_state(config)  # type: ignore[arg-type]
        if after.next:  # paused on interrupt (human approval)
            return RunOutcome("interrupted", None)
        return RunOutcome("completed", (after.values or {}).get("outcome"))
