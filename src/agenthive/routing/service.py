"""Routing service used by the graph's ``route`` node (blueprint §13).

Modes (``ROUTING_MODE``):
* ``baseline`` — deterministic rule (optionally ε-exploration among the safe arms
  via ``ROUTING_EXPLORE_EPSILON`` to collect data for OPE).
* ``shadow``   — execute the baseline; record what the active policy *would*
  have chosen (no user impact).
* ``adaptive`` — the active policy chooses (it always keeps ε ≥ 0.05 so logged
  propensities stay positive).

Every decision is persisted with its context and propensity; rewards are
attached when the execution finishes.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Any

import numpy as np
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agenthive.config import Settings
from agenthive.db.models import (
    EvalResult,
    Execution,
    Feedback,
    GuardrailEvent,
    Report,
    RoutingDecision,
    RoutingPolicy,
    Subtask,
    ToolCall,
)
from agenthive.domain.contracts import Arm
from agenthive.domain.enums import ExecutionStatus, GuardrailAction
from agenthive.logging_config import get_logger
from agenthive.routing.bandits import ARMS, Policy, featurize, policy_from_dict
from agenthive.routing.baseline import baseline_arm
from agenthive.routing.reward import RewardInputs, compute_reward

log = get_logger(__name__)
MIN_ADAPTIVE_EPSILON = 0.05
LATENCY_REF_S = 300.0


@dataclass(frozen=True, slots=True)
class RoutingDecisionResult:
    arm: Arm
    propensity: float
    mode: str
    context: dict[str, Any]
    shadow_arm: str | None = None
    policy_version: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "arm": self.arm.value,
            "propensity": self.propensity,
            "mode": self.mode,
            "context": self.context,
            "shadow_arm": self.shadow_arm,
            "policy_version": self.policy_version,
        }


class RoutingService:
    def __init__(
        self,
        settings: Settings,
        sessionmaker: async_sessionmaker[AsyncSession],
        policy: Policy | None,
        policy_version: str | None,
        explore_epsilon: float = 0.0,
        seed: int | None = None,
    ) -> None:
        self.settings = settings
        self._sm = sessionmaker
        self.policy = policy
        self.policy_version = policy_version
        self.explore_epsilon = explore_epsilon
        self._rng = np.random.default_rng(seed)

    @classmethod
    def from_settings(
        cls, settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]
    ) -> RoutingService:
        policy, version = None, None
        path = settings.routing_policy_path
        if settings.routing_mode in ("shadow", "adaptive") and path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            policy, version = policy_from_dict(data["policy"]), data["version"]
            policy.epsilon = max(policy.epsilon, MIN_ADAPTIVE_EPSILON)
        elif settings.routing_mode != "baseline":
            log.warning("routing.no_active_policy", mode=settings.routing_mode)
        return cls(
            settings,
            sessionmaker,
            policy,
            version,
            explore_epsilon=settings.routing_explore_epsilon,
        )

    def _baseline(self, ctx: dict[str, Any]) -> tuple[Arm, float]:
        base = baseline_arm(ctx["task_category"], ctx["complexity"], ctx["n_subtasks"])
        eps = self.explore_epsilon
        if eps <= 0:
            return base, 1.0
        probs = np.full(len(ARMS), eps / len(ARMS))
        probs[ARMS.index(base)] += 1 - eps
        i = int(self._rng.choice(len(ARMS), p=probs))
        return ARMS[i], float(probs[i])

    async def choose(self, execution_id: uuid.UUID, ctx: dict[str, Any]) -> RoutingDecisionResult:
        mode = self.settings.routing_mode if self.policy is not None else "baseline"
        shadow = None
        if mode == "adaptive" and self.policy is not None:
            arm, prop = self.policy.choose(featurize(ctx), self._rng)
        else:
            arm, prop = self._baseline(ctx)
            if mode == "shadow" and self.policy is not None:
                shadow = ARMS[int(np.argmax(self.policy.probabilities(featurize(ctx))))].value
        decision = RoutingDecisionResult(
            arm=arm,
            propensity=prop,
            mode=mode,
            context=ctx,
            shadow_arm=shadow,
            policy_version=self.policy_version,
        )
        async with self._sm() as s:
            policy_id = None
            if self.policy_version:
                policy_id = await s.scalar(
                    sa.select(RoutingPolicy.id).where(RoutingPolicy.version == self.policy_version)
                )
            s.add(
                RoutingDecision(
                    execution_id=execution_id,
                    policy_id=policy_id,
                    mode=mode,
                    context=ctx,
                    arm=arm.value,
                    shadow_arm=shadow,
                    propensity=prop,
                )
            )
            await s.commit()
        return decision

    async def record_outcome(self, execution_id: uuid.UUID) -> float | None:
        async with self._sm() as s:
            inputs = await reward_inputs(s, execution_id, self.settings)
            if inputs is None:
                return None
            reward, comps = compute_reward(inputs)
            await s.execute(
                sa.update(RoutingDecision)
                .where(RoutingDecision.execution_id == execution_id)
                .values(reward=reward, reward_components=comps)
            )
            await s.commit()
            return reward


async def reward_inputs(
    s: AsyncSession, execution_id: uuid.UUID, settings: Settings
) -> RewardInputs | None:
    exe = await s.get(Execution, execution_id)
    if exe is None or exe.started_at is None or exe.completed_at is None:
        return None
    quality: float | None = None
    source = "none"
    ev = await s.scalar(
        sa.select(EvalResult)
        .where(EvalResult.execution_id == execution_id)
        .order_by(EvalResult.created_at.desc())
    )
    if ev is not None and isinstance(ev.metrics.get("score"), int | float):
        quality, source = float(ev.metrics["score"]), "eval"
    if quality is None:
        fb = await s.scalar(sa.select(Feedback.rating).where(Feedback.execution_id == execution_id))
        if fb is not None:
            quality, source = (fb - 1) / 4, "feedback"
    if quality is None:
        statuses = list(
            await s.scalars(sa.select(Subtask.status).where(Subtask.execution_id == execution_id))
        )
        report_ok = await s.scalar(
            sa.select(sa.func.count())
            .select_from(Report)
            .where(Report.execution_id == execution_id)
        )
        violations = len((exe.final_result or {}).get("violations", []))
        if statuses:
            done = sum(st.value == "succeeded" for st in statuses) / len(statuses)
            quality = done * (1.0 if report_ok and not violations else 0.5)
            source = "deterministic"
    blocks = await s.scalar(
        sa.select(sa.func.count())
        .select_from(GuardrailEvent)
        .where(
            GuardrailEvent.execution_id == execution_id,
            GuardrailEvent.action == GuardrailAction.BLOCK,
        )
    )
    tool_errors = await s.scalar(
        sa.select(sa.func.count())
        .select_from(ToolCall)
        .where(ToolCall.execution_id == execution_id, ToolCall.status != "succeeded")
    )
    loops = await s.scalar(
        sa.select(sa.func.count())
        .select_from(GuardrailEvent)
        .where(GuardrailEvent.execution_id == execution_id, GuardrailEvent.rule == "loop_detected")
    )
    budget = float((exe.budget or {}).get("max_cost_usd", settings.budget_max_cost_usd))
    return RewardInputs(
        succeeded=exe.status is ExecutionStatus.SUCCEEDED,
        quality=quality,
        quality_source=source,
        latency_s=(exe.completed_at - exe.started_at).total_seconds(),
        latency_ref_s=LATENCY_REF_S,
        cost_usd=float(exe.est_cost_usd),
        cost_ref_usd=budget,
        guardrail_blocks=int(blocks or 0),
        tool_errors=int(tool_errors or 0),
        loops=int(loops or 0),
    )
