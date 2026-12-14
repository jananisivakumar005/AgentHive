"""Adaptive routing and evaluation tables (populated from Phase 6)."""

from __future__ import annotations

import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from agenthive.db.base import Base, CreatedAt, UUIDPk


class RoutingPolicy(UUIDPk, CreatedAt, Base):
    __tablename__ = "routing_policies"

    version: Mapped[str] = mapped_column(sa.String(64), unique=True, nullable=False)
    algorithm: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    arms: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    git_sha: Mapped[str | None] = mapped_column(sa.String(40))
    dataset_hash: Mapped[str | None] = mapped_column(sa.String(64))
    active: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=sa.false())


class RoutingDecision(UUIDPk, CreatedAt, Base):
    __tablename__ = "routing_decisions"
    __table_args__ = (
        sa.CheckConstraint("propensity > 0 AND propensity <= 1", name="propensity_range"),
    )

    execution_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("executions.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    policy_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("routing_policies.id", ondelete="SET NULL"), index=True
    )
    mode: Mapped[str] = mapped_column(sa.String(16), nullable=False)  # baseline|shadow|adaptive
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    arm: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    shadow_arm: Mapped[str | None] = mapped_column(sa.String(32))
    propensity: Mapped[float] = mapped_column(sa.Float, nullable=False)
    reward: Mapped[float | None] = mapped_column(sa.Float)
    reward_components: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class EvalRun(UUIDPk, CreatedAt, Base):
    __tablename__ = "eval_runs"

    dataset_version: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    mode: Mapped[str] = mapped_column(sa.String(16), nullable=False)  # replay|live
    git_sha: Mapped[str | None] = mapped_column(sa.String(40))
    policy_version: Mapped[str | None] = mapped_column(sa.String(64))
    models: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")


class EvalResult(UUIDPk, CreatedAt, Base):
    __tablename__ = "eval_results"
    __table_args__ = (sa.UniqueConstraint("eval_run_id", "case_id"),)

    eval_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("eval_runs.id", ondelete="CASCADE"), nullable=False
    )
    case_id: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("executions.id", ondelete="SET NULL")
    )
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    passed: Mapped[bool] = mapped_column(sa.Boolean, nullable=False)
