"""LangGraph execution state (blueprint §8.2).

Only small, JSON-friendly values live here so checkpoints stay compact and free
of raw business data: tool payloads are in the ``evidence`` table, the state
keeps ``EvidenceMeta`` summaries and IDs.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


def merge_dict(a: dict[str, Any] | None, b: dict[str, Any] | None) -> dict[str, Any]:
    return {**(a or {}), **(b or {})}


def merge_list_dict(
    a: dict[str, list[Any]] | None, b: dict[str, list[Any]] | None
) -> dict[str, list[Any]]:
    out = {k: list(v) for k, v in (a or {}).items()}
    for k, v in (b or {}).items():
        out.setdefault(k, []).extend(v)
    return out


def sum_usage(a: dict[str, float] | None, b: dict[str, float] | None) -> dict[str, float]:
    out = dict(a or {})
    for k, v in (b or {}).items():
        out[k] = out.get(k, 0) + v
    return out


class ExecutionState(TypedDict, total=False):
    execution_id: str
    user_id: str
    role: str
    objective: str
    deliver_to: dict[str, Any] | None  # optional external delivery => HITL approval
    file_ids: list[str]
    started_at: float  # epoch seconds; survives resume

    memory_context: list[str]
    plan: dict[str, Any] | None
    plan_feedback: str | None
    replans: int

    arm: str
    routing: dict[str, Any] | None

    subtask_status: Annotated[dict[str, str], merge_dict]
    results: Annotated[dict[str, dict[str, Any]], merge_dict]
    evidence: Annotated[dict[str, dict[str, Any]], merge_dict]
    verdicts: Annotated[dict[str, list[dict[str, Any]]], merge_list_dict]
    revisions: Annotated[dict[str, int], merge_dict]
    current: str | None
    handoffs: int
    tool_calls: int
    fingerprints: Annotated[list[str], operator.add]

    pending_approval: dict[str, Any] | None
    approvals: Annotated[dict[str, dict[str, Any]], merge_dict]

    report: dict[str, Any] | None
    report_revisions: int
    errors: Annotated[list[dict[str, Any]], operator.add]
    outcome: str | None  # succeeded | partial | failed | cancelled
