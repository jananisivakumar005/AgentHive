"""Execution lifecycle tables (blueprint §11).

Large payloads (tool outputs) live in ``evidence.payload``; graph state only
holds evidence IDs. Prompt/response bodies are NOT stored here (privacy, §17.3).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from agenthive.db.base import Base, CreatedAt, UUIDPk, enum_column
from agenthive.domain.enums import (
    AgentName,
    ApprovalStatus,
    Complexity,
    EvidenceKind,
    ExecutionStatus,
    GuardrailAction,
    GuardrailLayer,
    JobKind,
    JobStatus,
    RunStatus,
    SubtaskStatus,
    TaskCategory,
    ToolCallStatus,
)


def _fk(table: str, *, nullable: bool = False, ondelete: str = "CASCADE") -> Mapped[Any]:
    return mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey(f"{table}.id", ondelete=ondelete),
        nullable=nullable,
        index=True,
    )


class Execution(UUIDPk, CreatedAt, Base):
    __tablename__ = "executions"
    __table_args__ = (
        # Idempotent task submission: one execution per (user, Idempotency-Key).
        sa.Index(
            "uq_executions_user_idem",
            "user_id",
            "idempotency_key",
            unique=True,
            postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        ),
        sa.Index("ix_executions_user_created", "user_id", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = _fk("users")
    objective: Mapped[str] = mapped_column(sa.Text, nullable=False)
    task_category: Mapped[TaskCategory | None] = mapped_column(
        enum_column(TaskCategory, name="task_category")
    )
    complexity: Mapped[Complexity | None] = mapped_column(
        enum_column(Complexity, name="complexity")
    )
    plan: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[ExecutionStatus] = mapped_column(
        enum_column(ExecutionStatus, name="execution_status"),
        nullable=False,
        server_default=ExecutionStatus.QUEUED.value,
        index=True,
    )
    idempotency_key: Mapped[str | None] = mapped_column(sa.String(128))
    budget: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    # Request options, e.g. {"deliver_to": {"channel": "email", "recipient": "..."}}.
    options: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    file_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    tokens_in: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")
    tokens_out: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")
    est_cost_usd: Mapped[Decimal] = mapped_column(
        sa.Numeric(12, 6), nullable=False, server_default="0"
    )
    error: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    final_result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    started_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class Subtask(UUIDPk, CreatedAt, Base):
    __tablename__ = "subtasks"
    __table_args__ = (sa.UniqueConstraint("execution_id", "key"),)

    execution_id: Mapped[uuid.UUID] = _fk("executions")
    key: Mapped[str] = mapped_column(sa.String(8), nullable=False)  # "t1".."t99"
    agent: Mapped[AgentName] = mapped_column(
        enum_column(AgentName, name="subtask_agent"), nullable=False
    )
    description: Mapped[str] = mapped_column(sa.String(500), nullable=False)
    status: Mapped[SubtaskStatus] = mapped_column(
        enum_column(SubtaskStatus, name="subtask_status"),
        nullable=False,
        server_default=SubtaskStatus.PENDING.value,
    )
    attempts: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False, server_default="0")
    depends_on: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    optional: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=sa.false())


class AgentRun(UUIDPk, Base):
    __tablename__ = "agent_runs"

    execution_id: Mapped[uuid.UUID] = _fk("executions")
    subtask_id: Mapped[uuid.UUID | None] = _fk("subtasks", nullable=True)
    agent: Mapped[AgentName] = mapped_column(
        enum_column(AgentName, name="run_agent"), nullable=False
    )
    attempt: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False, server_default="1")
    status: Mapped[RunStatus] = mapped_column(
        enum_column(RunStatus, name="run_status"), nullable=False
    )
    summary: Mapped[str | None] = mapped_column(sa.String(2000))  # user-visible; never CoT
    started_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )
    ended_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class LLMCall(UUIDPk, CreatedAt, Base):
    __tablename__ = "llm_calls"

    execution_id: Mapped[uuid.UUID] = _fk("executions")
    agent_run_id: Mapped[uuid.UUID | None] = _fk("agent_runs", nullable=True)
    provider: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    model: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    tokens_in: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")
    tokens_out: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")
    cost_usd: Mapped[Decimal] = mapped_column(sa.Numeric(12, 6), nullable=False, server_default="0")
    latency_ms: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    outcome: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    fallback_used: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, server_default=sa.false()
    )


class ToolCall(UUIDPk, CreatedAt, Base):
    __tablename__ = "tool_calls"
    __table_args__ = (sa.Index("ix_tool_calls_server_tool", "server", "tool"),)

    execution_id: Mapped[uuid.UUID] = _fk("executions")
    agent_run_id: Mapped[uuid.UUID | None] = _fk("agent_runs", nullable=True)
    server: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    tool: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    args_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    args_redacted: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    status: Mapped[ToolCallStatus] = mapped_column(
        enum_column(ToolCallStatus, name="tool_call_status"), nullable=False
    )
    error_code: Mapped[str | None] = mapped_column(sa.String(32))
    latency_ms: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(sa.String(64), index=True)


class Evidence(CreatedAt, Base):
    __tablename__ = "evidence"

    id: Mapped[str] = mapped_column(sa.String(32), primary_key=True)  # e.g. "ev_<hex>"
    execution_id: Mapped[uuid.UUID] = _fk("executions")
    tool_call_id: Mapped[uuid.UUID | None] = _fk("tool_calls", nullable=True, ondelete="SET NULL")
    kind: Mapped[EvidenceKind] = mapped_column(
        enum_column(EvidenceKind, name="evidence_kind"), nullable=False
    )
    source_ref: Mapped[str] = mapped_column(sa.Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    untrusted: Mapped[bool] = mapped_column(sa.Boolean, nullable=False)


class Approval(UUIDPk, CreatedAt, Base):
    __tablename__ = "approvals"

    execution_id: Mapped[uuid.UUID] = _fk("executions")
    action: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    justification: Mapped[str] = mapped_column(sa.String(2000), nullable=False)
    payload_digest: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    status: Mapped[ApprovalStatus] = mapped_column(
        enum_column(ApprovalStatus, name="approval_status"),
        nullable=False,
        server_default=ApprovalStatus.PENDING.value,
        index=True,
    )
    idempotency_key: Mapped[str | None] = mapped_column(sa.String(64), unique=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")
    )
    reason: Mapped[str | None] = mapped_column(sa.String(1000))
    decided_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)


class GuardrailEvent(UUIDPk, CreatedAt, Base):
    __tablename__ = "guardrail_events"
    __table_args__ = (sa.Index("ix_guardrail_events_layer_rule", "layer", "rule"),)

    execution_id: Mapped[uuid.UUID | None] = _fk("executions", nullable=True)
    user_id: Mapped[uuid.UUID | None] = _fk("users", nullable=True, ondelete="SET NULL")
    layer: Mapped[GuardrailLayer] = mapped_column(
        enum_column(GuardrailLayer, name="guardrail_layer"), nullable=False
    )
    rule: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    action: Mapped[GuardrailAction] = mapped_column(
        enum_column(GuardrailAction, name="guardrail_action"), nullable=False
    )
    detail_redacted: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )


class Report(UUIDPk, CreatedAt, Base):
    __tablename__ = "reports"

    execution_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("executions.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    md_path: Mapped[str] = mapped_column(sa.Text, nullable=False)
    pdf_path: Mapped[str | None] = mapped_column(sa.Text)
    evidence_map: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")


class Job(UUIDPk, CreatedAt, Base):
    """Durable Postgres job queue (blueprint A.6).

    Claimed with ``SELECT ... FOR UPDATE SKIP LOCKED``; a lease (``locked_until``)
    lets another worker reclaim a job if its worker dies.
    """

    __tablename__ = "jobs"
    __table_args__ = (
        sa.Index("ix_jobs_claimable", "run_after", postgresql_where=sa.text("status = 'queued'")),
        sa.Index("ix_jobs_lease", "locked_until", postgresql_where=sa.text("status = 'running'")),
    )

    execution_id: Mapped[uuid.UUID] = _fk("executions")
    kind: Mapped[JobKind] = mapped_column(enum_column(JobKind, name="job_kind"), nullable=False)
    status: Mapped[JobStatus] = mapped_column(
        enum_column(JobStatus, name="job_status"),
        nullable=False,
        server_default=JobStatus.QUEUED.value,
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    attempts: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False, server_default="0")
    max_attempts: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False, server_default="3")
    run_after: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )
    locked_until: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    locked_by: Mapped[str | None] = mapped_column(sa.String(128))
    last_error: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        server_default=sa.func.now(),
        onupdate=sa.func.now(),
        nullable=False,
    )


class Notification(UUIDPk, CreatedAt, Base):
    """Outbound notifications. External channels require an approved Approval."""

    __tablename__ = "notifications"

    execution_id: Mapped[uuid.UUID | None] = _fk("executions", nullable=True, ondelete="SET NULL")
    approval_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("approvals.id", ondelete="SET NULL")
    )
    channel: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    recipient: Mapped[str] = mapped_column(sa.String(320), nullable=False)
    subject: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    status: Mapped[str] = mapped_column(sa.String(16), nullable=False)  # sent|outbox|failed
    idempotency_key: Mapped[str] = mapped_column(sa.String(128), unique=True, nullable=False)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
