"""Reward function (blueprint §13.5).

    r = wQ·Q + wS·S − wL·L̂ − wC·Ĉ − P      clipped to [−1, 1]

Q (quality) uses the best ground truth available, in this order:
  1. benchmark score from ``eval_results`` (eval runs),
  2. human feedback rating mapped to [0, 1],
  3. the fraction of *deterministic* critic checks that passed.
The critic's LLM soft score is never used: an LLM grading its own system's
output is not ground truth.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

REWARD_VERSION = "r1"
WEIGHTS = {"quality": 0.45, "success": 0.20, "latency": 0.15, "cost": 0.15}
PENALTY_GUARDRAIL_BLOCK = 0.10
PENALTY_TOOL_ERROR = 0.02
PENALTY_LOOP = 0.20
MAX_PENALTY = 0.5


@dataclass(frozen=True, slots=True)
class RewardInputs:
    succeeded: bool
    quality: float | None  # 0..1 from eval/feedback/deterministic checks
    quality_source: str  # eval | feedback | deterministic | none
    latency_s: float
    latency_ref_s: float  # e.g. category p95
    cost_usd: float
    cost_ref_usd: float  # e.g. per-execution budget
    guardrail_blocks: int = 0
    tool_errors: int = 0
    loops: int = 0


def compute_reward(i: RewardInputs) -> tuple[float, dict[str, float | str]]:
    q = i.quality if i.quality is not None else 0.0
    s = 1.0 if i.succeeded else 0.0
    lat = min(i.latency_s / max(i.latency_ref_s, 1e-6), 2.0) / 2.0
    cost = min(i.cost_usd / max(i.cost_ref_usd, 1e-9), 2.0) / 2.0
    penalty = min(
        MAX_PENALTY,
        PENALTY_GUARDRAIL_BLOCK * i.guardrail_blocks
        + PENALTY_TOOL_ERROR * i.tool_errors
        + PENALTY_LOOP * i.loops,
    )
    r = (
        WEIGHTS["quality"] * q
        + WEIGHTS["success"] * s
        - WEIGHTS["latency"] * lat
        - WEIGHTS["cost"] * cost
        - penalty
    )
    r = max(-1.0, min(1.0, r))
    comps: dict[str, float | str] = {
        "quality": round(q, 4),
        "success": s,
        "latency_norm": round(lat, 4),
        "cost_norm": round(cost, 4),
        "penalty": round(penalty, 4),
        "quality_source": i.quality_source,
        "version": REWARD_VERSION,
    }
    comps.update(
        {
            f"raw_{k}": v
            for k, v in asdict(i).items()
            if isinstance(v, int | float) and not isinstance(v, bool)
        }
    )
    return round(r, 6), comps
