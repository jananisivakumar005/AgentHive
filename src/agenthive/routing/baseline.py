"""Deterministic baseline routing rule (blueprint §13.2). Always available."""

from __future__ import annotations

from agenthive.domain.contracts import Arm


def baseline_arm(task_category: str, complexity: str, n_subtasks: int) -> Arm:
    if complexity == "high" or n_subtasks >= 5:
        return Arm.THOROUGH
    if complexity == "low" and n_subtasks <= 2:
        return Arm.ECONOMY
    return Arm.BALANCED
