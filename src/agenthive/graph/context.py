"""Per-execution runtime dependencies, passed to nodes via LangGraph config.

Not checkpointed: rebuilt by the worker on every (re)start, so a resumed run
gets fresh connections while its *decisions* (plan, arm, results) come from
the checkpointed state.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from langchain_core.runnables import RunnableConfig

from agenthive.config import Settings
from agenthive.domain.contracts import STRATEGIES, Arm, StrategyConfig
from agenthive.domain.enums import ExecutionStatus, Role
from agenthive.domain.errors import AppError, ErrorCode
from agenthive.execution.events import EventPublisher
from agenthive.execution.recorder import ExecutionRecorder
from agenthive.llm.base import LLMRequest, LLMResponse
from agenthive.llm.client import Budget, LLMClient
from agenthive.reporting.store import ReportStore
from agenthive.tools.gateway import ToolGateway

if TYPE_CHECKING:
    from agenthive.guardrails.output import OutputGuard
    from agenthive.memory.service import MemoryService
    from agenthive.routing.service import RoutingService


@dataclass
class RunContext:
    settings: Settings
    execution_id: uuid.UUID
    user_id: uuid.UUID
    role: Role
    llm: LLMClient
    tools: ToolGateway
    recorder: ExecutionRecorder
    events: EventPublisher
    budget: Budget
    cancel_requested: Callable[[], Awaitable[bool]]
    files: list[dict[str, Any]] = field(default_factory=list)
    memory: MemoryService | None = None
    routing: RoutingService | None = None
    output_guard: OutputGuard | None = None
    report_store: ReportStore | None = None
    options: dict[str, Any] = field(default_factory=dict)
    clock: Callable[[], float] = time.time

    def strategy(self, arm: str | None) -> StrategyConfig:
        return STRATEGIES[Arm(arm)] if arm else STRATEGIES[Arm.BALANCED]

    async def llm_call(self, request: LLMRequest, run_id: uuid.UUID | None) -> LLMResponse:
        async def sink(resp: LLMResponse, _req: LLMRequest) -> None:
            await self.recorder.record_llm(self.execution_id, run_id, resp)

        return await self.llm.complete(request, budget=self.budget, on_usage=sink)

    async def check_limits(self, state: dict[str, Any]) -> None:
        """Raise a classified error if any hard execution limit is hit."""
        s = self.settings
        if await self.cancel_requested():
            raise AppError(ErrorCode.CONFLICT, "cancelled by user", extra={"cancel": True})
        elapsed = self.clock() - float(state.get("started_at") or self.clock())
        if elapsed > s.budget_max_seconds:
            raise AppError(ErrorCode.TIMEOUT, f"execution exceeded {s.budget_max_seconds}s")
        if int(state.get("handoffs") or 0) >= s.budget_max_handoffs:
            raise AppError(ErrorCode.BUDGET_EXCEEDED, "maximum agent handoffs reached")
        if int(state.get("tool_calls") or 0) >= s.budget_max_tool_calls:
            raise AppError(ErrorCode.BUDGET_EXCEEDED, "maximum tool calls reached")
        self.budget.check()

    async def set_status(self, status: ExecutionStatus, **fields: Any) -> None:
        await self.recorder.set_status(self.execution_id, status, **fields)
        await self.events.publish(self.execution_id, "status", status=status.value)


def ctx_of(config: RunnableConfig) -> RunContext:
    ctx = (config.get("configurable") or {}).get("ctx")
    if not isinstance(ctx, RunContext):
        raise RuntimeError("RunContext missing from graph config")
    return ctx
