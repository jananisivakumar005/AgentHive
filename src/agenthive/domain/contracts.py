"""Typed contracts exchanged between graph nodes and agents (blueprint §7.1, §8.3).

These are the *only* shapes agents can hand to one another. Everything is
validated by Pydantic; nothing free-form crosses an agent boundary.
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from agenthive.domain.enums import AgentName, Complexity, EvidenceKind, TaskCategory

SPECIALISTS: frozenset[AgentName] = frozenset(
    {AgentName.RESEARCH, AgentName.DATA_ANALYST, AgentName.DATABASE}
)
SUBTASK_ID = re.compile(r"^t[0-9]{1,2}$")
MAX_SUBTASKS = 8


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------- plan


class SubTask(_Strict):
    id: str = Field(pattern=SUBTASK_ID.pattern)
    description: str = Field(min_length=5, max_length=500)
    agent: Literal["research", "data_analyst", "database"]
    depends_on: list[str] = Field(default_factory=list, max_length=MAX_SUBTASKS)
    expected_output: str = Field(max_length=300)
    success_criteria: list[str] = Field(default_factory=list, max_length=5)
    optional: bool = False


class Plan(_Strict):
    objective_restated: str = Field(max_length=600)
    task_category: TaskCategory
    complexity: Complexity
    subtasks: list[SubTask] = Field(min_length=1, max_length=MAX_SUBTASKS)

    @model_validator(mode="after")
    def _unique_ids(self) -> Plan:
        ids = [s.id for s in self.subtasks]
        if len(ids) != len(set(ids)):
            raise ValueError("subtask ids must be unique")
        return self


# --------------------------------------------------------------------- evidence


class EvidenceMeta(_Strict):
    """Small, checkpoint-friendly reference. Full payload lives in the DB."""

    id: str
    kind: EvidenceKind
    tool: str
    source_ref: str
    untrusted: bool
    summary: str = Field(default="", max_length=2000)
    numbers: dict[str, float] = Field(default_factory=dict)  # flattened numeric values
    urls: list[str] = Field(default_factory=list)


class Finding(_Strict):
    statement: str = Field(min_length=1, max_length=1500)
    evidence_ids: list[str] = Field(min_length=1, max_length=10)


class Usage(_Strict):
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    llm_calls: int = 0
    tool_calls: int = 0

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            tokens_in=self.tokens_in + other.tokens_in,
            tokens_out=self.tokens_out + other.tokens_out,
            cost_usd=round(self.cost_usd + other.cost_usd, 8),
            llm_calls=self.llm_calls + other.llm_calls,
            tool_calls=self.tool_calls + other.tool_calls,
        )


class ErrorInfo(_Strict):
    code: str
    message: str = Field(max_length=1000)
    retryable: bool = False
    node: str | None = None


class AgentResult(_Strict):
    subtask_id: str
    agent: AgentName
    status: Literal["succeeded", "failed", "needs_approval"]
    summary: str = Field(max_length=1000)  # user-visible progress text, never CoT
    findings: list[Finding] = Field(default_factory=list, max_length=20)
    evidence_ids: list[str] = Field(default_factory=list)
    error: ErrorInfo | None = None
    approval_action: str | None = None


# ---------------------------------------------------------------- tool loop I/O


class ToolCallDecision(_Strict):
    """What a specialist LLM may return on each loop step."""

    action: Literal["call_tool", "finish"]
    tool: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    progress_note: str = Field(default="", max_length=300)  # concise, user-visible
    findings: list[Finding] = Field(default_factory=list, max_length=20)
    summary: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def _consistent(self) -> ToolCallDecision:
        if self.action == "call_tool" and not self.tool:
            raise ValueError("call_tool requires 'tool'")
        return self


# ----------------------------------------------------------------------- critic


class CheckResult(_Strict):
    name: str
    passed: bool
    hard: bool
    detail: str = Field(default="", max_length=500)


class SoftReview(_Strict):
    """LLM-produced review. Recorded, never used as ground-truth reward."""

    score: float = Field(ge=0, le=1)
    unsupported_claims: list[str] = Field(default_factory=list, max_length=10)
    missing: list[str] = Field(default_factory=list, max_length=10)
    feedback: str = Field(default="", max_length=800)


class CriticVerdict(_Strict):
    subtask_id: str
    decision: Literal["approve", "revise", "reject"]
    checks: list[CheckResult]
    soft: SoftReview | None = None
    feedback: str = Field(default="", max_length=1000)

    @property
    def hard_pass(self) -> bool:
        return all(c.passed for c in self.checks if c.hard)


# ----------------------------------------------------------------------- report


class ReportSection(_Strict):
    heading: str = Field(max_length=120)
    body: str = Field(max_length=6000)  # may contain {{ev:<id>.<key>}} placeholders


class ReportDraft(_Strict):
    title: str = Field(max_length=200)
    executive_summary: str = Field(max_length=3000)
    sections: list[ReportSection] = Field(min_length=1, max_length=10)
    limitations: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("sections")
    @classmethod
    def _non_empty(cls, v: list[ReportSection]) -> list[ReportSection]:
        if not any(s.body.strip() for s in v):
            raise ValueError("report must have content")
        return v


# ---------------------------------------------------------------------- routing


class Arm(StrEnum):
    ECONOMY = "economy"
    BALANCED = "balanced"
    THOROUGH = "thorough"


class StrategyConfig(_Strict):
    """A complete, pre-approved execution strategy (blueprint §13.1).

    The bandit can only choose *which* of these to use; it cannot construct
    new ones, and none of them can widen permissions or exceed hard budgets.
    """

    arm: Arm
    planner_tier: Literal["fast", "strong"]
    specialist_tier: Literal["fast", "strong"]
    max_revisions: int = Field(ge=0, le=2)
    research_breadth: int = Field(ge=1, le=8)


STRATEGIES: dict[Arm, StrategyConfig] = {
    Arm.ECONOMY: StrategyConfig(
        arm=Arm.ECONOMY,
        planner_tier="fast",
        specialist_tier="fast",
        max_revisions=1,
        research_breadth=3,
    ),
    Arm.BALANCED: StrategyConfig(
        arm=Arm.BALANCED,
        planner_tier="strong",
        specialist_tier="fast",
        max_revisions=2,
        research_breadth=5,
    ),
    Arm.THOROUGH: StrategyConfig(
        arm=Arm.THOROUGH,
        planner_tier="strong",
        specialist_tier="strong",
        max_revisions=2,
        research_breadth=8,
    ),
}
