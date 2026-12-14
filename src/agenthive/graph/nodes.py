"""LangGraph nodes (blueprint §8.1).

Each node is small and returns a partial state update. Every node is wrapped
by ``guarded`` which converts classified failures into terminal outcomes, so an
exception never leaves an execution in an undefined state.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from functools import wraps
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from agenthive.agents import critic as critic_agent
from agenthive.agents.report import draft_report
from agenthive.agents.specialist import run_specialist
from agenthive.agents.supervisor import (
    blocked_subtasks,
    propose_plan,
    ready_subtasks,
    validate_plan,
)
from agenthive.domain.contracts import AgentResult, ErrorInfo, Plan
from agenthive.domain.enums import (
    AgentName,
    ApprovalStatus,
    ExecutionStatus,
    RunStatus,
    SubtaskStatus,
)
from agenthive.domain.errors import AppError, ErrorCode
from agenthive.graph.context import ctx_of
from agenthive.graph.state import ExecutionState
from agenthive.guardrails.claims import allowlist_from_text
from agenthive.logging_config import get_logger
from agenthive.reporting.assembler import assemble
from agenthive.routing.baseline import baseline_arm
from agenthive.telemetry import span
from agenthive.tools.gateway import ToolCallContext

log = get_logger(__name__)
MAX_REPLANS = 1
MAX_REPORT_REVISIONS = 1

Update = dict[str, Any]
NodeFn = Callable[[ExecutionState, RunnableConfig], Awaitable[Update]]


def _err(exc: AppError, node: str) -> dict[str, Any]:
    return ErrorInfo(
        code=exc.code.value, message=exc.detail[:1000], retryable=exc.retryable, node=node
    ).model_dump()


def guarded(name: str) -> Callable[[NodeFn], NodeFn]:
    """Convert AppErrors into terminal outcomes; unexpected errors propagate to the
    worker (which retries the job from the last checkpoint)."""

    def deco(fn: NodeFn) -> NodeFn:
        @wraps(fn)
        async def wrapper(state: ExecutionState, config: RunnableConfig) -> Update:
            try:
                with span(
                    f"node.{name}",
                    execution_id=state.get("execution_id"),
                    subtask=state.get("current"),
                ):
                    return await fn(state, config)
            except AppError as exc:
                ctx = ctx_of(config)
                outcome = "cancelled" if exc.extra.get("cancel") else "failed"
                if exc.code in (ErrorCode.BUDGET_EXCEEDED, ErrorCode.TIMEOUT) and any(
                    v == "succeeded" for v in (state.get("subtask_status") or {}).values()
                ):
                    outcome = "partial"
                log.warning("node.failed", node=name, code=exc.code.value, outcome=outcome)
                await ctx.events.publish(
                    ctx.execution_id,
                    "error",
                    node=name,
                    code=exc.code.value,
                    message=exc.detail[:300],
                )
                return {"errors": [_err(exc, name)], "outcome": outcome}

        return wrapper

    return deco


# ------------------------------------------------------------------ context


@guarded("load_context")
async def load_context(state: ExecutionState, config: RunnableConfig) -> Update:
    ctx = ctx_of(config)
    await ctx.set_status(ExecutionStatus.RUNNING)
    memory: list[str] = []
    if ctx.memory is not None:
        memory = await ctx.memory.recall(ctx.user_id, state["objective"])
        session_id = ctx.options.get("session_id")
        if session_id:
            memory = [
                *(await ctx.memory.recent_session(ctx.user_id, uuid.UUID(session_id))),
                *memory,
            ]
    await ctx.events.publish(ctx.execution_id, "context_loaded", memories=len(memory))
    return {"memory_context": memory}


# --------------------------------------------------------------------- plan


@guarded("plan")
async def plan(state: ExecutionState, config: RunnableConfig) -> Update:
    ctx = ctx_of(config)
    await ctx.check_limits(dict(state))
    run_id = await ctx.recorder.start_run(
        ctx.execution_id, AgentName.SUPERVISOR, None, int(state.get("replans") or 0) + 1
    )
    try:
        proposed = await propose_plan(
            ctx,
            objective=state["objective"],
            memory=state.get("memory_context") or [],
            feedback=state.get("plan_feedback"),
            tier="strong",
            run_id=run_id,
        )
    except AppError:
        await ctx.recorder.end_run(run_id, RunStatus.FAILED, "planning failed")
        raise
    await ctx.recorder.end_run(
        run_id, RunStatus.SUCCEEDED, f"Planned {len(proposed.subtasks)} subtask(s)."
    )
    return {"plan": proposed.model_dump(mode="json"), "plan_feedback": None}


@guarded("validate_plan")
async def validate(state: ExecutionState, config: RunnableConfig) -> Update:
    ctx = ctx_of(config)
    p = Plan.model_validate(state["plan"])
    problems = validate_plan(
        p, has_files=bool(ctx.files), role=ctx.role, max_subtasks=ctx.settings.budget_max_subtasks
    )
    if problems:
        replans = int(state.get("replans") or 0)
        await ctx.events.publish(ctx.execution_id, "plan_rejected", problems=problems[:10])
        if replans >= MAX_REPLANS:
            raise AppError(
                ErrorCode.VALIDATION, "plan failed validation: " + "; ".join(problems[:5])
            )
        return {
            "plan": None,
            "plan_feedback": "\n".join(f"- {x}" for x in problems),
            "replans": replans + 1,
        }
    await ctx.recorder.save_plan(ctx.execution_id, p)
    await ctx.events.publish(ctx.execution_id, "plan", plan=p.model_dump(mode="json"))
    return {"subtask_status": {s.id: SubtaskStatus.PENDING.value for s in p.subtasks}}


def after_validate(state: ExecutionState) -> str:
    if state.get("outcome"):
        return "finalize"
    return "plan" if state.get("plan") is None else "route"


# -------------------------------------------------------------------- route


@guarded("route")
async def route(state: ExecutionState, config: RunnableConfig) -> Update:
    ctx = ctx_of(config)
    if state.get("arm"):  # resumed run: keep the original decision
        return {}
    p = state["plan"] or {}
    features = {
        "task_category": p["task_category"],
        "complexity": p["complexity"],
        "n_subtasks": len(p["subtasks"]),
        "has_files": bool(ctx.files),
        "needs_db": any(s["agent"] == "database" for s in p["subtasks"]),
        "needs_web": any(s["agent"] == "research" for s in p["subtasks"]),
        "objective_len": len(state["objective"]),
    }
    if ctx.routing is not None:
        decision = await ctx.routing.choose(ctx.execution_id, features)
        arm, routing = decision.arm.value, decision.as_dict()
    else:
        arm = baseline_arm(p["task_category"], p["complexity"], len(p["subtasks"])).value
        routing = {"mode": "baseline", "arm": arm, "propensity": 1.0, "context": features}
    await ctx.events.publish(ctx.execution_id, "routing", arm=arm, mode=routing["mode"])
    return {"arm": arm, "routing": routing}


# ----------------------------------------------------------------- schedule


@guarded("schedule")
async def schedule(state: ExecutionState, config: RunnableConfig) -> Update:
    ctx = ctx_of(config)
    await ctx.check_limits(dict(state))
    p = state["plan"] or {}
    status = dict(state.get("subtask_status") or {})
    update: Update = {}
    blocked = blocked_subtasks(p, status)
    if blocked:
        for key in blocked:
            st = next(s for s in p["subtasks"] if s["id"] == key)
            new = SubtaskStatus.SKIPPED if st["optional"] else SubtaskStatus.FAILED
            status[key] = new.value
            await ctx.recorder.update_subtask(ctx.execution_id, key, new)
        update["subtask_status"] = {k: status[k] for k in blocked}
    ready = ready_subtasks(p, status)
    update["current"] = ready[0] if ready else None
    return update


def after_schedule(state: ExecutionState) -> str:
    if state.get("outcome"):
        return "finalize"
    if state.get("current"):
        return "run_specialist"
    statuses = (state.get("subtask_status") or {}).values()
    return "report" if any(s == "succeeded" for s in statuses) else "finalize"


# ---------------------------------------------------------------- specialist


def _subtask(state: ExecutionState, key: str) -> dict[str, Any]:
    return next(s for s in (state["plan"] or {})["subtasks"] if s["id"] == key)


def _dependency_inputs(state: ExecutionState, st: dict[str, Any]) -> list[dict[str, Any]]:
    results = state.get("results") or {}
    return [
        {"subtask": d, "summary": results[d]["summary"], "findings": results[d]["findings"]}
        for d in st["depends_on"]
        if d in results and (state.get("subtask_status") or {}).get(d) == "succeeded"
    ]


@guarded("run_specialist")
async def specialist(state: ExecutionState, config: RunnableConfig) -> Update:
    ctx = ctx_of(config)
    key = state["current"] or ""
    st = _subtask(state, key)
    strategy = ctx.strategy(state.get("arm"))
    verdicts = (state.get("verdicts") or {}).get(key, [])
    feedback = verdicts[-1]["feedback"] if verdicts else None
    attempt = len(verdicts) + 1
    await ctx.recorder.update_subtask(
        ctx.execution_id, key, SubtaskStatus.RUNNING, increment_attempts=True
    )
    await ctx.events.publish(
        ctx.execution_id,
        "subtask_started",
        subtask=key,
        agent=st["agent"],
        attempt=attempt,
        description=st["description"],
    )
    run_id = await ctx.recorder.start_run(ctx.execution_id, AgentName(st["agent"]), key, attempt)
    try:
        out = await run_specialist(
            ctx,
            subtask=st,
            inputs=_dependency_inputs(state, st),
            feedback=feedback,
            tier=strategy.specialist_tier,
            breadth=strategy.research_breadth,
            attempt=attempt,
            run_id=run_id,
        )
    except AppError:
        await ctx.recorder.end_run(run_id, RunStatus.FAILED, "agent error")
        raise
    res = out.result
    await ctx.recorder.end_run(run_id, RunStatus(res.status), res.summary)
    fp = hashlib.sha256(
        json.dumps(
            [key, res.model_dump(mode="json", exclude={"summary"})], sort_keys=True, default=str
        ).encode()
    ).hexdigest()[:16]
    return {
        "results": {key: res.model_dump(mode="json")},
        "evidence": {k: v.model_dump(mode="json") for k, v in out.evidence.items()},
        "handoffs": int(state.get("handoffs") or 0) + 1,
        "tool_calls": int(state.get("tool_calls") or 0) + out.tool_calls,
        "fingerprints": [fp],
    }


def after_specialist(state: ExecutionState) -> str:
    if state.get("outcome"):
        return "finalize"
    key = state.get("current") or ""
    res = (state.get("results") or {}).get(key, {})
    if res.get("status") == "failed":
        return "handle_failure"
    fps = state.get("fingerprints") or []
    if fps and fps.count(fps[-1]) > 1:  # identical output after revision => loop
        return "handle_failure"
    return "critic"


# -------------------------------------------------------------------- critic


@guarded("critic")
async def critic(state: ExecutionState, config: RunnableConfig) -> Update:
    ctx = ctx_of(config)
    key = state["current"] or ""
    st = _subtask(state, key)
    res = AgentResult.model_validate((state.get("results") or {})[key])
    strategy = ctx.strategy(state.get("arm"))
    revisions = int((state.get("revisions") or {}).get(key, 0))
    evidence = state.get("evidence") or {}
    allowed = set(res.evidence_ids)
    for dep in st["depends_on"]:
        allowed |= set(((state.get("results") or {}).get(dep) or {}).get("evidence_ids", []))
    run_id = await ctx.recorder.start_run(ctx.execution_id, AgentName.CRITIC, key, revisions + 1)
    verdict = await critic_agent.review(
        ctx,
        subtask=st,
        result=res,
        evidence=evidence,
        allowed_ids=allowed,
        objective=state["objective"],
        revisions_left=strategy.max_revisions - revisions,
        tier="fast",
        run_id=run_id,
    )
    await ctx.recorder.end_run(run_id, RunStatus.SUCCEEDED, f"Verdict: {verdict.decision}")
    await ctx.events.publish(
        ctx.execution_id,
        "critic",
        subtask=key,
        decision=verdict.decision,
        failed_checks=[c.name for c in verdict.checks if not c.passed],
        soft_score=verdict.soft.score if verdict.soft else None,
    )
    update: Update = {"verdicts": {key: [verdict.model_dump(mode="json")]}}
    if verdict.decision == "approve":
        update["subtask_status"] = {key: SubtaskStatus.SUCCEEDED.value}
        await ctx.recorder.update_subtask(ctx.execution_id, key, SubtaskStatus.SUCCEEDED)
    elif verdict.decision == "revise":
        update["revisions"] = {key: revisions + 1}
        await ctx.recorder.update_subtask(ctx.execution_id, key, SubtaskStatus.NEEDS_REVISION)
    return update


def after_critic(state: ExecutionState) -> str:
    if state.get("outcome"):
        return "finalize"
    key = state.get("current") or ""
    last = ((state.get("verdicts") or {}).get(key) or [{}])[-1]
    return {"approve": "schedule", "revise": "run_specialist"}.get(
        last.get("decision", ""), "handle_failure"
    )


@guarded("handle_failure")
async def handle_failure(state: ExecutionState, config: RunnableConfig) -> Update:
    ctx = ctx_of(config)
    key = state["current"] or ""
    st = _subtask(state, key)
    new = SubtaskStatus.SKIPPED if st["optional"] else SubtaskStatus.FAILED
    await ctx.recorder.update_subtask(ctx.execution_id, key, new)
    await ctx.events.publish(ctx.execution_id, "subtask_" + new.value, subtask=key)
    return {"subtask_status": {key: new.value}, "current": None}


# -------------------------------------------------------------------- report


def _limitations(state: ExecutionState) -> list[str]:
    out = []
    for st in (state.get("plan") or {}).get("subtasks", []):
        s = (state.get("subtask_status") or {}).get(st["id"])
        if s in ("failed", "skipped"):
            out.append(
                f"Subtask {st['id']} ({st['description'][:120]}) was {s}; "
                "its question is not answered by this report."
            )
    return out


def _methodology(state: ExecutionState) -> list[str]:
    lines = []
    for st in (state.get("plan") or {}).get("subtasks", []):
        status = (state.get("subtask_status") or {}).get(st["id"], "pending")
        lines.append(f"{st['id']} — {st['agent']} agent: {st['description'][:160]} ({status})")
    lines.append(
        f"Execution strategy: {state.get('arm')}. Every intermediate result was "
        "checked by the Critic (evidence references, numbers and URLs verified "
        "deterministically). All figures are computed by tools, not by the language "
        "model."
    )
    return lines


@guarded("report")
async def report(state: ExecutionState, config: RunnableConfig) -> Update:
    ctx = ctx_of(config)
    await ctx.check_limits(dict(state))
    status = state.get("subtask_status") or {}
    results = [r for k, r in (state.get("results") or {}).items() if status.get(k) == "succeeded"]
    evidence = state.get("evidence") or {}
    revision = int(state.get("report_revisions") or 0)
    feedback = (state.get("report") or {}).get("feedback") if revision else None
    run_id = await ctx.recorder.start_run(ctx.execution_id, AgentName.REPORT, None, revision + 1)
    draft = await draft_report(
        ctx,
        objective=state["objective"],
        results=results,
        evidence=evidence,
        feedback=feedback,
        tier="strong",
        run_id=run_id,
    )
    used = sorted({e for r in results for e in r.get("evidence_ids", [])})
    stored = await ctx.recorder.load_evidence(ctx.execution_id, used)
    assembled = assemble(
        draft,
        payloads={k: v["payload"] for k, v in stored.items()},
        sources={k: v["source_ref"] for k, v in stored.items()},
        allow=allowlist_from_text(state["objective"]),
        methodology=_methodology(state),
        extra_limitations=_limitations(state),
    )
    if ctx.output_guard is not None:
        assembled = await ctx.output_guard.apply_to_report(ctx, assembled)
    await ctx.recorder.end_run(
        run_id,
        RunStatus.SUCCEEDED,
        f"Report drafted ({len(assembled.violations)} validation issue(s)).",
    )
    return {
        "report": {
            "title": assembled.title,
            "markdown": assembled.markdown,
            "violations": assembled.violations,
            "evidence_map": assembled.evidence_map,
            "feedback": "\n".join(assembled.violations[:20]),
        },
        "report_revisions": revision + 1,
    }


def after_report(state: ExecutionState) -> str:
    if state.get("outcome"):
        return "finalize"
    rep = state.get("report") or {}
    if rep.get("violations") and int(state.get("report_revisions") or 0) <= MAX_REPORT_REVISIONS:
        return "report"
    return (
        "approval_gate"
        if (state.get("pending_approval") is None and state.get("deliver_to"))
        else "finalize"
    )


# ------------------------------------------------------------ approval (HITL)


def delivery_digest(execution_id: str, deliver_to: dict[str, Any], title: str) -> str:
    body = json.dumps({"execution": execution_id, "to": deliver_to, "title": title}, sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest()


@guarded("approval_gate")
async def approval_gate(state: ExecutionState, config: RunnableConfig) -> Update:
    """Pause for a human decision before the report leaves the platform.

    Idempotent: LangGraph re-runs this node on resume, so the approval row is
    get-or-create by idempotency key, and the decision is re-read from the DB
    (the authoritative record), not trusted from the resume payload.
    """
    ctx = ctx_of(config)
    deliver_to = state.get("deliver_to")
    if not deliver_to:
        return {}
    title = (state.get("report") or {}).get("title", "")
    digest = delivery_digest(str(ctx.execution_id), deliver_to, title)
    approval = await ctx.recorder.get_or_create_approval(
        ctx.execution_id,
        action="deliver_report",
        justification=f"Send report '{title[:120]}' via {deliver_to.get('channel')} to "
        f"{deliver_to.get('recipient')}",
        payload_digest=digest,
        idempotency_key=f"{ctx.execution_id}:deliver_report",
        expires_at=datetime.now(UTC) + timedelta(hours=24),
    )
    if approval.status is ApprovalStatus.PENDING:
        await ctx.set_status(ExecutionStatus.AWAITING_APPROVAL)
        await ctx.events.publish(
            ctx.execution_id,
            "approval_requested",
            approval_id=str(approval.id),
            action=approval.action,
            justification=approval.justification,
        )
        interrupt({"approval_id": str(approval.id)})
        approval = await ctx.recorder.get_approval(approval.id) or approval
        await ctx.set_status(ExecutionStatus.RUNNING)
    info: dict[str, Any] = {
        "id": str(approval.id),
        "status": approval.status.value,
        "digest": digest,
    }
    if approval.status is not ApprovalStatus.APPROVED:
        await ctx.events.publish(
            ctx.execution_id, "approval_" + approval.status.value, approval_id=str(approval.id)
        )
        return {"pending_approval": info, "approvals": {"deliver_report": info}}
    outcome = await ctx.tools.call(
        ToolCallContext(
            execution_id=ctx.execution_id,
            user_id=ctx.user_id,
            role=ctx.role,
            agent=AgentName.REPORT,
            subtask_id="deliver",
            approval_id=str(approval.id),
        ),
        "create_notification",
        {
            "channel": deliver_to.get("channel"),
            "recipient": deliver_to.get("recipient"),
            "subject": title[:200],
            "body": (state.get("report") or {}).get("markdown", "")[:20000],
            "approval_id": str(approval.id),
            "payload_digest": digest,
            "idempotency_key": f"{ctx.execution_id}:deliver",
        },
    )
    info["delivered"] = outcome.ok
    await ctx.events.publish(
        ctx.execution_id, "delivered" if outcome.ok else "delivery_failed", error=outcome.error_code
    )
    return {"pending_approval": info, "approvals": {"deliver_report": info}}


# ------------------------------------------------------------------ finalize


async def finalize(state: ExecutionState, config: RunnableConfig) -> Update:
    ctx = ctx_of(config)
    statuses = state.get("subtask_status") or {}
    outcome = state.get("outcome")
    rep = state.get("report")
    if outcome is None:
        if rep is None:
            outcome = "failed"
        elif any(v == "failed" for v in statuses.values()) or (rep.get("violations")):
            outcome = "partial"
        else:
            outcome = "succeeded"
    report_id: uuid.UUID | None = None
    if rep is not None and ctx.report_store is not None:
        from agenthive.reporting.assembler import AssembledReport

        report_id = await ctx.report_store.save(
            ctx.execution_id,
            AssembledReport(
                title=rep["title"],
                markdown=rep["markdown"],
                evidence_map=rep["evidence_map"],
                violations=rep["violations"],
            ),
        )
    final = {
        "outcome": outcome,
        "report_id": str(report_id) if report_id else None,
        "title": rep["title"] if rep else None,
        "subtasks": statuses,
        "arm": state.get("arm"),
        "violations": (rep or {}).get("violations", []),
        "errors": state.get("errors") or [],
        "approval": (state.get("approvals") or {}).get("deliver_report"),
    }
    status_map = {
        "succeeded": ExecutionStatus.SUCCEEDED,
        "partial": ExecutionStatus.PARTIAL,
        "failed": ExecutionStatus.FAILED,
        "cancelled": ExecutionStatus.CANCELLED,
    }
    errors = state.get("errors") or []
    err = errors[-1] if errors and outcome in ("failed", "cancelled") else None
    await ctx.recorder.set_status(
        ctx.execution_id, status_map[outcome], final_result=final, error=err
    )
    if ctx.memory is not None:
        if outcome == "succeeded" and rep is not None:
            await ctx.memory.remember_execution(
                ctx.user_id, ctx.execution_id, state["objective"], rep["markdown"]
            )
        session_id = ctx.options.get("session_id")
        if session_id:
            sid = uuid.UUID(session_id)
            await ctx.memory.add_session_message(ctx.user_id, sid, "user", state["objective"])
            await ctx.memory.add_session_message(
                ctx.user_id, sid, "assistant", f"{outcome}: {rep['title'] if rep else 'no report'}"
            )
    if ctx.routing is not None and state.get("routing"):
        await ctx.routing.record_outcome(ctx.execution_id)
    await ctx.events.publish(
        ctx.execution_id, "completed", outcome=outcome, report_id=final["report_id"]
    )
    return {"outcome": outcome}
