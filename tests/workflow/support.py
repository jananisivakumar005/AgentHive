"""Test doubles for workflow tests.

* ``FakeGateway`` stands in for the MCP layer (tested separately in tests/mcp
  against real servers). It still applies the permission matrix and writes
  real evidence rows, so the graph, critic and report code paths are genuine.
* ``Script`` drives the ``ScriptedProvider`` per agent turn.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agenthive.db.models import Execution, User
from agenthive.domain.contracts import Plan, ReportDraft, SoftReview, ToolCallDecision
from agenthive.domain.enums import AgentName, EvidenceKind, JobKind, Role, ToolCallStatus
from agenthive.execution.recorder import ExecutionRecorder
from agenthive.jobs.queue import enqueue
from agenthive.llm.base import LLMRequest
from agenthive.security.passwords import hash_password
from agenthive.security.permissions import TOOL_REGISTRY, tool_allowed
from agenthive.tools.gateway import ToolCallContext, ToolOutcome, ToolSpec

SALES_ROWS = [
    {"quarter": "2025-Q2", "revenue": 872857.0},
    {"quarter": "2025-Q3", "revenue": 498926.0},
]


@dataclass
class FakeGateway:
    recorder: ExecutionRecorder
    handlers: dict[str, Callable[[dict[str, Any]], Any]] = field(default_factory=dict)
    calls: list[tuple[str, str, dict[str, Any]]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.handlers.setdefault(
            "execute_readonly_query", lambda a: {"rows": SALES_ROWS, "row_count": 2}
        )
        self.handlers.setdefault("calculate_statistics", lambda a: {"mean": 685891.5})
        self.handlers.setdefault("create_notification", lambda a: {"sent": True})

    def tools_for(self, agent: AgentName) -> list[ToolSpec]:
        return [
            ToolSpec(
                name=t,
                server=TOOL_REGISTRY[t][0],
                description=f"fake {t}",
                input_schema={"properties": {}, "required": []},
            )
            for t in sorted(TOOL_REGISTRY)
            if tool_allowed(agent, t)
        ]

    async def call(self, ctx: ToolCallContext, tool: str, args: dict[str, Any]) -> ToolOutcome:
        self.calls.append((ctx.agent.value, tool, args))
        if not tool_allowed(ctx.agent, tool):
            return ToolOutcome(ok=False, tool=tool, error_code="FORBIDDEN")
        data = self.handlers[tool](args)
        tc = await self.recorder.record_tool(
            ctx.execution_id,
            ctx.agent_run_id,
            server=TOOL_REGISTRY[tool][0],
            tool=tool,
            args=args,
            status=ToolCallStatus.SUCCEEDED,
            error_code=None,
            latency_ms=1,
            idempotency_key=None,
        )
        meta = await self.recorder.save_evidence(
            ctx.execution_id,
            tc,
            kind=EvidenceKind.SQL_RESULT,
            tool=tool,
            source_ref=f"fake:{tool}",
            payload={"_args": args, "result": data},
            untrusted=False,
        )
        return ToolOutcome(ok=True, tool=tool, data=data, evidence=meta, latency_ms=1)


_EV = re.compile(r'"evidence_id": "(ev_[0-9a-f]+)"')


def last_evidence_id(req: LLMRequest) -> str | None:
    for m in reversed(req.messages):
        found = _EV.findall(m.content)
        if found:
            return found[-1]
    return None


def all_evidence_ids(req: LLMRequest) -> list[str]:
    return re.findall(r"ev_[0-9a-f]{12}", json.dumps([m.content for m in req.messages]))


def db_plan(**over: Any) -> dict[str, Any]:
    plan = {
        "objective_restated": "Compare Q2 and Q3 2025 revenue",
        "task_category": "business_analytics",
        "complexity": "low",
        "subtasks": [
            {
                "id": "t1",
                "description": "Query quarterly revenue for 2025",
                "agent": "database",
                "depends_on": [],
                "expected_output": "revenue per quarter",
                "success_criteria": ["Q2 and Q3 values"],
                "optional": False,
            }
        ],
    }
    plan.update(over)
    Plan.model_validate(plan)
    return plan


@dataclass
class Script:
    """Default happy path; override per-agent behaviour with callables."""

    plan: dict[str, Any] = field(default_factory=db_plan)
    finding: Callable[[str], str] = lambda eid: "Q3 revenue was 498,926 vs 872,857 in Q2."
    soft_score: float = 0.9
    report_body: Callable[[str], str] = lambda eid: (
        f"Q3 revenue fell to {{{{ev:{eid}.result.rows.1.revenue|money}}}} "
        f"from {{{{ev:{eid}.result.rows.0.revenue|money}}}} [{eid}]."
    )
    counts: dict[str, int] = field(default_factory=dict)
    on_specialist: Callable[[LLMRequest, int], dict[str, Any] | None] | None = None
    supervisor_error: BaseException | None = None

    def __call__(self, req: LLMRequest) -> Any:
        agent = req.tags.get("agent", "")
        n = self.counts.get(agent, 0)
        self.counts[agent] = n + 1
        model = req.response_model
        if model is Plan:
            if self.supervisor_error is not None:
                err, self.supervisor_error = self.supervisor_error, None
                return err
            return self.plan
        if model is ToolCallDecision:
            if self.on_specialist is not None:
                custom = self.on_specialist(req, n)
                if custom is not None:
                    return custom
            eid = last_evidence_id(req)
            if eid is None:
                return {
                    "action": "call_tool",
                    "tool": "execute_readonly_query",
                    "arguments": {"sql": "SELECT quarter, revenue FROM q"},
                    "progress_note": "Querying revenue by quarter",
                }
            return {
                "action": "finish",
                "summary": "Revenue retrieved.",
                "findings": [{"statement": self.finding(eid), "evidence_ids": [eid]}],
            }
        if model is SoftReview:
            return {
                "score": self.soft_score,
                "unsupported_claims": [],
                "missing": [],
                "feedback": "",
            }
        if model is ReportDraft:
            ids = all_evidence_ids(req)
            eid = ids[0] if ids else "ev_000000000000"
            return {
                "title": "Quarterly revenue review",
                "executive_summary": f"Revenue declined in Q3 [{eid}].",
                "sections": [{"heading": "Findings", "body": self.report_body(eid)}],
                "limitations": ["Synthetic data."],
            }
        raise AssertionError(f"unexpected request for {agent} {model}")


async def create_execution(
    sm: async_sessionmaker[AsyncSession],
    *,
    objective: str = "Why did revenue drop in Q3 2025?",
    role: Role = Role.ANALYST,
    options: dict[str, Any] | None = None,
    budget: dict[str, Any] | None = None,
) -> uuid.UUID:
    async with sm() as s:
        user = await s.scalar(sa.select(User).where(User.email == f"{role.value}@wf.test"))
        if user is None:
            user = User(email=f"{role.value}@wf.test", password_hash=hash_password("x"), role=role)
            s.add(user)
            await s.flush()
        exe = Execution(
            user_id=user.id, objective=objective, options=options or {}, budget=budget or {}
        )
        s.add(exe)
        await s.flush()
        enqueue(s, exe.id, JobKind.RUN)
        await s.commit()
        return exe.id


def now() -> float:
    return time.time()
