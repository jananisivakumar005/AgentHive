"""Bounded tool-using loop shared by the Research, Data Analyst and Database agents.

Provider-neutral design: instead of vendor-specific function calling, each turn
the model returns a validated ``ToolCallDecision`` JSON object. That keeps the
loop identical across Gemini/Bedrock/scripted providers and makes every step a
typed, loggable record.

Code-enforced limits per subtask: tool allowlist, max tool calls, duplicate-call
detection (loop guard), and a forced finish when the budget is spent.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from typing import Any

from agenthive.agents.prompts import SPECIALIST_SYSTEM, tool_catalog
from agenthive.domain.contracts import AgentResult, ErrorInfo, EvidenceMeta, ToolCallDecision
from agenthive.domain.enums import AgentName, GuardrailAction, GuardrailLayer
from agenthive.domain.errors import ErrorCode
from agenthive.graph.context import RunContext
from agenthive.llm.base import LLMRequest, Message, Tier
from agenthive.security.permissions import APPROVAL_REQUIRED_TOOLS, tool_allowed
from agenthive.tools.gateway import ToolCallContext, ToolOutcome

MAX_IDENTICAL_CALLS = 2


@dataclass
class SpecialistOutput:
    result: AgentResult
    evidence: dict[str, EvidenceMeta] = field(default_factory=dict)
    tool_calls: int = 0
    invalid_tool_calls: int = 0


def _call_key(tool: str, args: dict[str, Any]) -> str:
    return hashlib.sha256(
        f"{tool}:{json.dumps(args, sort_keys=True, default=str)}".encode()
    ).hexdigest()[:16]


def _brief(
    subtask: dict[str, Any],
    inputs: list[dict[str, Any]],
    ctx: RunContext,
    feedback: str | None,
    breadth: int,
) -> str:
    lines = [
        f"Subtask {subtask['id']}: {subtask['description']}",
        f"Expected output: {subtask['expected_output']}",
    ]
    if subtask.get("success_criteria"):
        lines.append("Success criteria: " + "; ".join(subtask["success_criteria"]))
    if subtask["agent"] == "data_analyst" and ctx.files:
        lines.append(
            "Files: " + json.dumps([{"file_id": f["id"], "name": f["filename"]} for f in ctx.files])
        )
    if subtask["agent"] == "research":
        lines.append(f"Consult up to {breadth} distinct sources; note where sources conflict.")
    if inputs:
        lines.append("Results from earlier subtasks (you may cite their evidence ids):")
        for item in inputs:
            lines.append(json.dumps(item, default=str)[:3000])
    if feedback:
        lines.append(f"A reviewer asked for revisions:\n{feedback}")
    return "\n".join(lines)


async def run_specialist(
    ctx: RunContext,
    *,
    subtask: dict[str, Any],
    inputs: list[dict[str, Any]],
    feedback: str | None,
    tier: Tier,
    breadth: int,
    attempt: int,
    run_id: uuid.UUID | None,
) -> SpecialistOutput:
    agent = AgentName(subtask["agent"])
    max_calls = ctx.settings.budget_max_tool_calls_per_subtask
    specs = [t for t in ctx.tools.tools_for(agent) if tool_allowed(agent, t.name)]
    system = SPECIALIST_SYSTEM.format(
        agent=agent.value, max_calls=max_calls, tools=tool_catalog(specs)
    )
    messages = [Message("user", _brief(subtask, inputs, ctx, feedback, breadth))]
    out = SpecialistOutput(
        result=AgentResult(subtask_id=subtask["id"], agent=agent, status="failed", summary="")
    )
    seen: dict[str, ToolOutcome] = {}
    repeats: dict[str, int] = {}
    tool_ctx = ToolCallContext(
        execution_id=ctx.execution_id,
        user_id=ctx.user_id,
        role=ctx.role,
        agent=agent,
        subtask_id=subtask["id"],
        attempt=attempt,
        agent_run_id=run_id,
    )

    for _step in range(max_calls + 2):
        forced = out.tool_calls >= max_calls
        if forced:
            messages.append(
                Message(
                    "user",
                    "Tool budget exhausted. Reply with action=finish "
                    "now using the evidence you have.",
                )
            )
        resp = await ctx.llm_call(
            LLMRequest(
                system=system,
                messages=messages,
                tier=tier,
                response_model=ToolCallDecision,
                tags={"agent": agent.value, "subtask": subtask["id"]},
            ),
            run_id,
        )
        decision: ToolCallDecision = resp.parsed
        messages.append(Message("assistant", resp.text[:4000]))

        if decision.action == "finish" or forced:
            if decision.action != "finish":
                break
            out.result = AgentResult(
                subtask_id=subtask["id"],
                agent=agent,
                status="succeeded",
                summary=decision.summary or "Completed.",
                findings=decision.findings,
                evidence_ids=sorted(out.evidence),
            )
            return out

        tool = decision.tool or ""
        args = decision.arguments
        await ctx.events.publish(
            ctx.execution_id,
            "tool_call",
            agent=agent.value,
            subtask=subtask["id"],
            tool=tool,
            note=decision.progress_note[:300],
        )
        if not tool_allowed(agent, tool):
            out.invalid_tool_calls += 1
            await ctx.recorder.guardrail(
                layer=GuardrailLayer.AGENT,
                rule="tool_not_allowed",
                action=GuardrailAction.BLOCK,
                execution_id=ctx.execution_id,
                user_id=ctx.user_id,
                detail={"agent": agent.value, "tool": tool[:64]},
            )
            messages.append(
                Message(
                    "user",
                    json.dumps(
                        {
                            "ok": False,
                            "error": "FORBIDDEN",
                            "message": f"tool '{tool[:64]}' is not available to you",
                        }
                    ),
                )
            )
            out.tool_calls += 1
            continue
        if tool in APPROVAL_REQUIRED_TOOLS:
            out.result = AgentResult(
                subtask_id=subtask["id"],
                agent=agent,
                status="needs_approval",
                summary=decision.progress_note,
                approval_action=json.dumps({"tool": tool, "args": args}),
            )
            return out

        key = _call_key(tool, args)
        repeats[key] = repeats.get(key, 0) + 1
        if repeats[key] > MAX_IDENTICAL_CALLS:
            out.result = AgentResult(
                subtask_id=subtask["id"],
                agent=agent,
                status="failed",
                summary="Stopped: the agent repeated the same tool call.",
                evidence_ids=sorted(out.evidence),
                error=ErrorInfo(
                    code=ErrorCode.LOOP_DETECTED.value, message=f"identical call to {tool} repeated"
                ),
            )
            await ctx.recorder.guardrail(
                layer=GuardrailLayer.AGENT,
                rule="loop_detected",
                action=GuardrailAction.BLOCK,
                execution_id=ctx.execution_id,
                detail={"agent": agent.value, "tool": tool},
            )
            return out
        if key in seen:
            outcome = seen[key]  # served from cache; not re-executed
        else:
            outcome = await ctx.tools.call(tool_ctx, tool, args)
            out.tool_calls += 1
            seen[key] = outcome
        if outcome.evidence is not None:
            out.evidence[outcome.evidence.id] = outcome.evidence
        if not outcome.ok and outcome.error_code in ("VALIDATION", "SQL_REJECTED", "FORBIDDEN"):
            out.invalid_tool_calls += 1
        await ctx.events.publish(
            ctx.execution_id,
            "tool_result",
            agent=agent.value,
            subtask=subtask["id"],
            tool=tool,
            ok=outcome.ok,
            error=outcome.error_code,
            evidence_id=outcome.evidence.id if outcome.evidence else None,
            latency_ms=outcome.latency_ms,
        )
        messages.append(Message("user", f"Tool result for {tool}:\n{outcome.for_llm()}"))

    out.result = AgentResult(
        subtask_id=subtask["id"],
        agent=agent,
        status="failed",
        summary="The agent did not finish within its tool budget.",
        evidence_ids=sorted(out.evidence),
        error=ErrorInfo(
            code=ErrorCode.BUDGET_EXCEEDED.value, message="tool budget exhausted without finishing"
        ),
    )
    return out
