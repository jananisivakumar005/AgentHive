"""Persistence of everything an execution does (blueprint §4 "Every execution must have").

Each method uses its own short transaction so records survive a crash mid-run
and the dashboard can show progress while the graph is still executing.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agenthive.db.models import (
    AgentRun,
    Approval,
    Evidence,
    Execution,
    GuardrailEvent,
    LLMCall,
    Subtask,
    ToolCall,
)
from agenthive.domain.contracts import EvidenceMeta, Plan
from agenthive.domain.enums import (
    AgentName,
    EvidenceKind,
    ExecutionStatus,
    GuardrailAction,
    GuardrailLayer,
    RunStatus,
    SubtaskStatus,
    ToolCallStatus,
)
from agenthive.execution import evidence as ev
from agenthive.llm.base import LLMResponse
from agenthive.logging_config import redact_processor


def args_digest(args: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(args, sort_keys=True, default=str).encode()).hexdigest()


class ExecutionRecorder:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sm = sessionmaker

    # ----------------------------------------------------------- execution
    async def set_status(
        self, execution_id: uuid.UUID, status: ExecutionStatus, **fields: Any
    ) -> None:
        values: dict[str, Any] = {"status": status, **fields}
        now = datetime.now(UTC)
        if status is ExecutionStatus.RUNNING:
            values.setdefault("started_at", now)
        if status in (
            ExecutionStatus.SUCCEEDED,
            ExecutionStatus.FAILED,
            ExecutionStatus.CANCELLED,
            ExecutionStatus.PARTIAL,
        ):
            values.setdefault("completed_at", now)
        async with self._sm() as s:
            await s.execute(
                sa.update(Execution).where(Execution.id == execution_id).values(**values)
            )
            await s.commit()

    async def get_execution(self, execution_id: uuid.UUID) -> Execution | None:
        async with self._sm() as s:
            return await s.get(Execution, execution_id)

    async def add_usage(
        self, execution_id: uuid.UUID, tokens_in: int, tokens_out: int, cost: float
    ) -> None:
        async with self._sm() as s:
            await s.execute(
                sa.update(Execution)
                .where(Execution.id == execution_id)
                .values(
                    tokens_in=Execution.tokens_in + tokens_in,
                    tokens_out=Execution.tokens_out + tokens_out,
                    est_cost_usd=Execution.est_cost_usd + Decimal(str(cost)),
                )
            )
            await s.commit()

    # ------------------------------------------------------------ subtasks
    async def save_plan(self, execution_id: uuid.UUID, plan: Plan) -> None:
        async with self._sm() as s:
            await s.execute(
                sa.update(Execution)
                .where(Execution.id == execution_id)
                .values(
                    plan=plan.model_dump(mode="json"),
                    task_category=plan.task_category,
                    complexity=plan.complexity,
                )
            )
            await s.execute(sa.delete(Subtask).where(Subtask.execution_id == execution_id))
            for st in plan.subtasks:
                s.add(
                    Subtask(
                        execution_id=execution_id,
                        key=st.id,
                        agent=AgentName(st.agent),
                        description=st.description,
                        depends_on=st.depends_on,
                        optional=st.optional,
                    )
                )
            await s.commit()

    async def update_subtask(
        self,
        execution_id: uuid.UUID,
        key: str,
        status: SubtaskStatus,
        *,
        increment_attempts: bool = False,
    ) -> None:
        values: dict[str, Any] = {"status": status}
        if increment_attempts:
            values["attempts"] = Subtask.attempts + 1
        async with self._sm() as s:
            await s.execute(
                sa.update(Subtask)
                .where(Subtask.execution_id == execution_id, Subtask.key == key)
                .values(**values)
            )
            await s.commit()

    async def _subtask_id(
        self, s: AsyncSession, execution_id: uuid.UUID, key: str | None
    ) -> uuid.UUID | None:
        if key is None:
            return None
        return await s.scalar(
            sa.select(Subtask.id).where(Subtask.execution_id == execution_id, Subtask.key == key)
        )

    # ---------------------------------------------------------- agent runs
    async def start_run(
        self, execution_id: uuid.UUID, agent: AgentName, subtask_key: str | None, attempt: int
    ) -> uuid.UUID:
        async with self._sm() as s:
            run = AgentRun(
                execution_id=execution_id,
                agent=agent,
                attempt=attempt,
                status=RunStatus.RUNNING,
                subtask_id=await self._subtask_id(s, execution_id, subtask_key),
            )
            s.add(run)
            await s.commit()
            return run.id

    async def end_run(self, run_id: uuid.UUID, status: RunStatus, summary: str | None) -> None:
        async with self._sm() as s:
            await s.execute(
                sa.update(AgentRun)
                .where(AgentRun.id == run_id)
                .values(status=status, summary=(summary or "")[:2000], ended_at=datetime.now(UTC))
            )
            await s.commit()

    # ------------------------------------------------------------ LLM calls
    async def record_llm(
        self,
        execution_id: uuid.UUID,
        run_id: uuid.UUID | None,
        resp: LLMResponse,
        outcome: str = "ok",
    ) -> None:
        async with self._sm() as s:
            s.add(
                LLMCall(
                    execution_id=execution_id,
                    agent_run_id=run_id,
                    provider=resp.provider,
                    model=resp.model,
                    tokens_in=resp.tokens_in,
                    tokens_out=resp.tokens_out,
                    cost_usd=Decimal(str(resp.cost_usd)),
                    latency_ms=resp.latency_ms,
                    outcome=outcome,
                    fallback_used=resp.fallback_used,
                )
            )
            await s.commit()
        await self.add_usage(execution_id, resp.tokens_in, resp.tokens_out, resp.cost_usd)

    # ----------------------------------------------------- tools + evidence
    async def record_tool(
        self,
        execution_id: uuid.UUID,
        run_id: uuid.UUID | None,
        *,
        server: str,
        tool: str,
        args: dict[str, Any],
        status: ToolCallStatus,
        error_code: str | None,
        latency_ms: int,
        idempotency_key: str | None,
    ) -> uuid.UUID:
        safe_args = dict(redact_processor(None, "", {"a": args}))["a"]
        async with self._sm() as s:
            row = ToolCall(
                execution_id=execution_id,
                agent_run_id=run_id,
                server=server,
                tool=tool,
                args_hash=args_digest(args),
                args_redacted=safe_args,
                status=status,
                error_code=error_code,
                latency_ms=latency_ms,
                idempotency_key=idempotency_key,
            )
            s.add(row)
            await s.commit()
            return row.id

    async def save_evidence(
        self,
        execution_id: uuid.UUID,
        tool_call_id: uuid.UUID | None,
        *,
        kind: EvidenceKind,
        tool: str,
        source_ref: str,
        payload: Any,
        untrusted: bool,
    ) -> EvidenceMeta:
        eid = ev.evidence_id()
        stored = payload if isinstance(payload, dict) else {"value": payload}
        async with self._sm() as s:
            s.add(
                Evidence(
                    id=eid,
                    execution_id=execution_id,
                    tool_call_id=tool_call_id,
                    kind=kind,
                    source_ref=source_ref[:2000],
                    content_hash=ev.content_hash(stored),
                    payload=stored,
                    untrusted=untrusted,
                )
            )
            await s.commit()
        # Tool arguments are stored for re-computation but are not evidence values:
        # a number the agent passed in must never "support" a claim.
        public = {k: v for k, v in stored.items() if k != "_args"}
        return EvidenceMeta(
            id=eid,
            kind=kind,
            tool=tool,
            source_ref=source_ref[:500],
            untrusted=untrusted,
            summary=ev.summarize(public),
            numbers=ev.flatten_numbers(public),
            urls=ev.extract_urls(public),
        )

    async def load_evidence(
        self, execution_id: uuid.UUID, ids: list[str] | None = None
    ) -> dict[str, dict[str, Any]]:
        async with self._sm() as s:
            q = sa.select(Evidence).where(Evidence.execution_id == execution_id)
            if ids is not None:
                q = q.where(Evidence.id.in_(ids))
            rows = await s.scalars(q)
            return {
                r.id: {
                    "kind": r.kind.value,
                    "source_ref": r.source_ref,
                    "payload": r.payload,
                    "untrusted": r.untrusted,
                }
                for r in rows
            }

    # ----------------------------------------------------------- approvals
    async def get_or_create_approval(
        self,
        execution_id: uuid.UUID,
        *,
        action: str,
        justification: str,
        payload_digest: str,
        idempotency_key: str,
        expires_at: datetime,
    ) -> Approval:
        async with self._sm() as s:
            existing = await s.scalar(
                sa.select(Approval).where(Approval.idempotency_key == idempotency_key)
            )
            if existing is not None:
                return existing
            row = Approval(
                execution_id=execution_id,
                action=action,
                justification=justification[:2000],
                payload_digest=payload_digest,
                idempotency_key=idempotency_key,
                expires_at=expires_at,
            )
            s.add(row)
            await s.commit()
            return row

    async def get_approval(self, approval_id: uuid.UUID) -> Approval | None:
        async with self._sm() as s:
            return await s.get(Approval, approval_id)

    # --------------------------------------------------------- guardrails
    async def guardrail(
        self,
        *,
        layer: GuardrailLayer,
        rule: str,
        action: GuardrailAction,
        execution_id: uuid.UUID | None = None,
        user_id: uuid.UUID | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        safe = dict(redact_processor(None, "", dict(detail or {})))
        async with self._sm() as s:
            s.add(
                GuardrailEvent(
                    execution_id=execution_id,
                    user_id=user_id,
                    layer=layer,
                    rule=rule,
                    action=action,
                    detail_redacted=safe,
                )
            )
            await s.commit()
