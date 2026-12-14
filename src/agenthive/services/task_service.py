"""Task submission and lifecycle use cases."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from agenthive.api.schemas.tasks import TaskCreate
from agenthive.config import Settings
from agenthive.db.models import (
    Approval,
    Execution,
    Feedback,
    GuardrailEvent,
    UploadedFile,
    User,
)
from agenthive.domain.enums import (
    ApprovalStatus,
    ExecutionStatus,
    GuardrailAction,
    GuardrailLayer,
    JobKind,
)
from agenthive.domain.errors import AppError, ConflictError, ErrorCode, NotFoundError
from agenthive.guardrails.input import check_input
from agenthive.jobs.queue import enqueue
from agenthive.jobs.runner import cancel_key
from agenthive.security.rbac import Permission, has_permission
from agenthive.services.audit import record_audit

TERMINAL = {
    ExecutionStatus.SUCCEEDED,
    ExecutionStatus.FAILED,
    ExecutionStatus.CANCELLED,
    ExecutionStatus.PARTIAL,
}


class TaskService:
    def __init__(self, session: AsyncSession, settings: Settings, redis: Redis) -> None:
        self._s = session
        self._settings = settings
        self._redis = redis

    async def get_visible(self, user: User, task_id: uuid.UUID) -> Execution:
        exe = await self._s.get(Execution, task_id)
        # 404 (not 403) for other users' tasks: don't reveal that the ID exists.
        if exe is None or (
            exe.user_id != user.id and not has_permission(user.role, Permission.TASKS_READ_ALL)
        ):
            raise NotFoundError("Task not found")
        return exe

    async def submit(
        self, user: User, body: TaskCreate, idempotency_key: str | None
    ) -> tuple[Execution, list[str], bool]:
        if idempotency_key:
            existing = await self._s.scalar(
                sa.select(Execution).where(
                    Execution.user_id == user.id, Execution.idempotency_key == idempotency_key
                )
            )
            if existing is not None:
                if (
                    existing.objective != body.objective
                    and existing.objective != check_input(body.objective).sanitized
                ):
                    raise ConflictError("Idempotency-Key reused with a different request")
                return existing, [], True

        verdict = check_input(body.objective)
        for rule in verdict.rules:
            self._s.add(
                GuardrailEvent(
                    user_id=user.id,
                    layer=GuardrailLayer.INPUT,
                    rule=rule,
                    action=GuardrailAction.BLOCK if not verdict.allowed else GuardrailAction.WARN,
                    detail_redacted={
                        "score": verdict.injection_score,
                        "pii_kinds": verdict.pii_kinds,
                    },
                )
            )
        if verdict.pii_kinds and verdict.allowed:
            self._s.add(
                GuardrailEvent(
                    user_id=user.id,
                    layer=GuardrailLayer.INPUT,
                    rule="pii",
                    action=GuardrailAction.REDACT,
                    detail_redacted={"kinds": verdict.pii_kinds},
                )
            )
        if not verdict.allowed:
            await self._s.commit()
            raise AppError(
                ErrorCode.VALIDATION,
                "Request blocked by input guardrails",
                extra={"rules": verdict.rules},
            )

        await self._enforce_daily_quota(user)
        file_ids = [str(f) for f in body.file_ids]
        if file_ids:
            owned = await self._s.scalar(
                sa.select(sa.func.count())
                .select_from(UploadedFile)
                .where(UploadedFile.id.in_(body.file_ids), UploadedFile.user_id == user.id)
            )
            if owned != len(set(file_ids)):
                raise NotFoundError("One or more files not found")

        budget = self._budget(body)
        options: dict[str, Any] = {}
        if body.deliver_to is not None:
            options["deliver_to"] = body.deliver_to.model_dump()
        if body.session_id is not None:
            options["session_id"] = str(body.session_id)
        exe = Execution(
            user_id=user.id,
            objective=verdict.sanitized,
            file_ids=file_ids,
            idempotency_key=idempotency_key,
            budget=budget,
            options=options,
        )
        self._s.add(exe)
        await self._s.flush()
        enqueue(self._s, exe.id, JobKind.RUN, max_attempts=self._settings.job_max_attempts)
        await record_audit(
            self._s,
            action="task.submit",
            outcome="success",
            actor_user_id=user.id,
            target=str(exe.id),
        )
        await self._s.commit()
        warnings = list(verdict.warnings)
        if verdict.pii_kinds:
            warnings.append(
                f"Personal data was redacted from the objective: {', '.join(verdict.pii_kinds)}."
            )
        if verdict.rules and verdict.allowed and verdict.injection_score:
            warnings.append(
                "Parts of the request looked like instructions to the system; "
                "they will be treated as data."
            )
        return exe, warnings, False

    def _budget(self, body: TaskCreate) -> dict[str, Any]:
        s = self._settings
        out: dict[str, Any] = {}
        if body.budget:
            if body.budget.max_tokens:
                out["max_tokens"] = min(body.budget.max_tokens, s.budget_max_tokens)
            if body.budget.max_cost_usd:
                out["max_cost_usd"] = min(body.budget.max_cost_usd, s.budget_max_cost_usd)
        return out

    async def _enforce_daily_quota(self, user: User) -> None:
        start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        spent = await self._s.scalar(
            sa.select(sa.func.coalesce(sa.func.sum(Execution.est_cost_usd), 0)).where(
                Execution.user_id == user.id, Execution.created_at >= start
            )
        )
        if float(spent or 0) >= float(user.daily_cost_limit_usd):
            raise AppError(ErrorCode.BUDGET_EXCEEDED, "Daily cost quota reached")

    async def cancel(self, user: User, task_id: uuid.UUID) -> Execution:
        exe = await self.get_visible(user, task_id)
        if exe.status in TERMINAL:
            raise ConflictError(f"Task already {exe.status.value}")
        await self._redis.set(cancel_key(exe.id), "1", ex=24 * 3600)
        if exe.status in (ExecutionStatus.QUEUED, ExecutionStatus.AWAITING_APPROVAL):
            exe.status = ExecutionStatus.CANCELLED
            exe.completed_at = datetime.now(UTC)
            exe.final_result = {"outcome": "cancelled"}
            await self._s.execute(
                sa.update(Approval)
                .where(Approval.execution_id == exe.id, Approval.status == ApprovalStatus.PENDING)
                .values(status=ApprovalStatus.EXPIRED)
            )
        else:
            exe.status = ExecutionStatus.CANCELLING
        await record_audit(
            self._s,
            action="task.cancel",
            outcome="success",
            actor_user_id=user.id,
            target=str(exe.id),
        )
        await self._s.commit()
        return exe

    async def feedback(
        self, user: User, task_id: uuid.UUID, rating: int, labels: list[str], comment: str | None
    ) -> None:
        exe = await self.get_visible(user, task_id)
        if exe.user_id != user.id:
            raise NotFoundError("Task not found")
        if exe.status not in TERMINAL:
            raise ConflictError("Feedback is accepted once the task has finished")
        existing = await self._s.scalar(
            sa.select(Feedback).where(Feedback.execution_id == exe.id, Feedback.user_id == user.id)
        )
        if existing is None:
            self._s.add(
                Feedback(
                    execution_id=exe.id,
                    user_id=user.id,
                    rating=rating,
                    labels=labels,
                    comment=comment,
                )
            )
        else:
            existing.rating, existing.labels, existing.comment = rating, labels, comment
        await self._s.commit()

    async def decide(
        self, user: User, approval_id: uuid.UUID, decision: str, reason: str | None
    ) -> Approval:
        approval = await self._s.get(Approval, approval_id, with_for_update=True)
        if approval is None:
            raise NotFoundError("Approval not found")
        exe = await self.get_visible(user, approval.execution_id)
        if exe.user_id != user.id and not has_permission(user.role, Permission.TASKS_READ_ALL):
            raise NotFoundError("Approval not found")
        if approval.status is not ApprovalStatus.PENDING:
            raise ConflictError(f"Approval already {approval.status.value}")
        now = datetime.now(UTC)
        if approval.expires_at <= now:
            approval.status = ApprovalStatus.EXPIRED
        else:
            approval.status = (
                ApprovalStatus.APPROVED if decision == "approve" else ApprovalStatus.DENIED
            )
        approval.decided_by, approval.decided_at, approval.reason = user.id, now, reason
        await record_audit(
            self._s,
            action="approval.decide",
            outcome=approval.status.value,
            actor_user_id=user.id,
            target=str(approval.id),
            detail={"execution_id": str(exe.id)},
        )
        if exe.status is ExecutionStatus.AWAITING_APPROVAL:
            enqueue(
                self._s,
                exe.id,
                JobKind.RESUME,
                {"approval_id": str(approval.id)},
                max_attempts=self._settings.job_max_attempts,
            )
        await self._s.commit()
        return approval
