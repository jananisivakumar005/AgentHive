from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    HttpUrl,
    TypeAdapter,
    model_validator,
)

from agenthive.domain.enums import ApprovalStatus, ExecutionStatus, SubtaskStatus


class DeliverTo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: Literal["email", "webhook"]
    recipient: str = Field(max_length=320)

    @model_validator(mode="after")
    def _recipient_format(self) -> DeliverTo:
        if self.channel == "email":
            TypeAdapter(EmailStr).validate_python(self.recipient)
        else:
            url = HttpUrl(self.recipient)
            if url.scheme != "https":
                raise ValueError("webhook recipient must be https")
        return self


class BudgetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_tokens: int | None = Field(default=None, ge=1000)
    max_cost_usd: float | None = Field(default=None, gt=0)


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    objective: str = Field(min_length=10, max_length=4000)
    file_ids: list[uuid.UUID] = Field(default_factory=list, max_length=5)
    deliver_to: DeliverTo | None = None
    budget: BudgetRequest | None = None
    session_id: uuid.UUID | None = None  # groups follow-up tasks (short-term memory)


class TaskAccepted(BaseModel):
    task_id: uuid.UUID
    status: ExecutionStatus
    warnings: list[str] = []
    duplicate: bool = False


class SubtaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    agent: str
    description: str
    status: SubtaskStatus
    attempts: int
    depends_on: list[str]
    optional: bool


class TaskSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    objective: str
    status: ExecutionStatus
    task_category: str | None
    created_at: datetime
    completed_at: datetime | None
    est_cost_usd: Decimal
    tokens_in: int
    tokens_out: int


class TaskDetail(TaskSummary):
    user_id: uuid.UUID
    plan: dict[str, Any] | None
    started_at: datetime | None
    error: dict[str, Any] | None
    final_result: dict[str, Any] | None
    options: dict[str, Any]
    subtasks: list[SubtaskOut] = []


class TaskPage(BaseModel):
    items: list[TaskSummary]
    next_cursor: str | None


class TaskStatus(BaseModel):
    id: uuid.UUID
    status: ExecutionStatus
    subtasks: dict[str, str]
    progress: float


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: int = Field(ge=1, le=5)
    labels: list[
        Literal[
            "accurate", "inaccurate", "incomplete", "too_slow", "too_costly", "helpful", "unclear"
        ]
    ] = Field(default_factory=list, max_length=7)
    comment: str | None = Field(default=None, max_length=2000)


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    execution_id: uuid.UUID
    action: str
    justification: str
    status: ApprovalStatus
    created_at: datetime
    expires_at: datetime
    decided_at: datetime | None
    reason: str | None


class ApprovalDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "deny"]
    reason: str | None = Field(default=None, max_length=1000)


class FileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    mime: str
    size_bytes: int
    sha256: str
    created_at: datetime
