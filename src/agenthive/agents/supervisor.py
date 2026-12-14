"""Supervisor: objective -> validated Plan (blueprint §7.2, §8.3).

The LLM proposes; ``validate_plan`` (pure code) disposes. A plan that fails
validation is returned to the planner once with the errors, then the
execution fails rather than running an unvalidated plan.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from agenthive.agents.prompts import SUPERVISOR_SYSTEM
from agenthive.domain.contracts import MAX_SUBTASKS, SPECIALISTS, Plan
from agenthive.domain.enums import AgentName, Role
from agenthive.graph.context import RunContext
from agenthive.llm.base import LLMRequest, Message, Tier
from agenthive.security.permissions import ROLE_DENIED_SCOPES


async def propose_plan(
    ctx: RunContext,
    *,
    objective: str,
    memory: list[str],
    feedback: str | None,
    tier: Tier,
    run_id: uuid.UUID | None,
) -> Plan:
    files = [{"file_id": f["id"], "name": f["filename"], "type": f["mime"]} for f in ctx.files]
    parts = [
        f"Objective:\n<objective>\n{objective}\n</objective>",
        f"Uploaded files: {json.dumps(files) if files else 'none'}",
    ]
    if memory:
        parts.append("<memory>\n" + "\n".join(f"- {m}" for m in memory) + "\n</memory>")
    if feedback:
        parts.append(
            f"Your previous plan was rejected by validation:\n{feedback}\nProduce a corrected plan."
        )
    resp = await ctx.llm_call(
        LLMRequest(
            system=SUPERVISOR_SYSTEM,
            messages=[Message("user", "\n\n".join(parts))],
            tier=tier,
            response_model=Plan,
            tags={"agent": "supervisor"},
        ),
        run_id,
    )
    plan: Plan = resp.parsed
    return plan


def validate_plan(plan: Plan, *, has_files: bool, role: Role, max_subtasks: int) -> list[str]:
    """Return a list of problems; empty means the plan is executable."""
    errors: list[str] = []
    ids = {s.id for s in plan.subtasks}
    if len(plan.subtasks) > min(max_subtasks, MAX_SUBTASKS):
        errors.append(f"too many subtasks ({len(plan.subtasks)} > {max_subtasks})")
    for st in plan.subtasks:
        if AgentName(st.agent) not in SPECIALISTS:
            errors.append(f"{st.id}: unknown agent {st.agent}")
        for dep in st.depends_on:
            if dep not in ids:
                errors.append(f"{st.id}: depends on unknown subtask {dep}")
            if dep == st.id:
                errors.append(f"{st.id}: depends on itself")
        if st.agent == "data_analyst" and not has_files:
            errors.append(f"{st.id}: data_analyst requires uploaded files, none provided")
        if st.agent == "database" and "db.query" in ROLE_DENIED_SCOPES[role]:
            errors.append(f"{st.id}: your role may not query the database")
    if not errors and _has_cycle({s.id: s.depends_on for s in plan.subtasks}):
        errors.append("dependency graph contains a cycle")
    return errors


def _has_cycle(graph: dict[str, list[str]]) -> bool:
    state: dict[str, int] = {}

    def visit(node: str) -> bool:
        if state.get(node) == 1:
            return True
        if state.get(node) == 2:
            return False
        state[node] = 1
        if any(visit(d) for d in graph.get(node, []) if d in graph):
            return True
        state[node] = 2
        return False

    return any(visit(n) for n in graph)


def ready_subtasks(plan: dict[str, Any], status: dict[str, str]) -> list[str]:
    done = {"succeeded", "skipped"}
    out = []
    for st in plan["subtasks"]:
        if status.get(st["id"], "pending") != "pending":
            continue
        if all(status.get(d) in done for d in st["depends_on"]):
            out.append(st["id"])
    return out


def blocked_subtasks(plan: dict[str, Any], status: dict[str, str]) -> list[str]:
    """Pending subtasks that can never run because a dependency failed."""
    failed = {k for k, v in status.items() if v == "failed"}
    changed = True
    blocked: set[str] = set()
    while changed:
        changed = False
        for st in plan["subtasks"]:
            if (
                status.get(st["id"], "pending") == "pending"
                and st["id"] not in blocked
                and any(d in failed or d in blocked for d in st["depends_on"])
            ):
                blocked.add(st["id"])
                changed = True
    return sorted(blocked)
