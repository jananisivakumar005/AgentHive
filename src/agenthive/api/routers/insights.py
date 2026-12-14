"""Metrics, evaluations, routing performance, memory and job administration.

Every number here is computed by SQL over recorded data at request time —
nothing is hardcoded or synthetic (simulation results are served separately
and labelled ``mode: simulation``).
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Query, Response, status

from agenthive.api.deps import ContainerDep, CurrentUser, SessionDep, api_rate_limit, require
from agenthive.db.models import (
    AgentRun,
    EvalResult,
    EvalRun,
    Execution,
    GuardrailEvent,
    Job,
    LLMCall,
    RoutingDecision,
    RoutingPolicy,
    ToolCall,
    UploadedFile,
    User,
)
from agenthive.domain.enums import JobStatus
from agenthive.domain.errors import NotFoundError
from agenthive.jobs.queue import JobQueue
from agenthive.security.rbac import Permission
from agenthive.services.audit import record_audit

metrics = APIRouter(prefix="/metrics", tags=["metrics"], dependencies=[Depends(api_rate_limit)])
evaluations = APIRouter(prefix="/evaluations", tags=["evaluations"])
routing = APIRouter(prefix="/routing", tags=["routing"])
memory = APIRouter(tags=["memory"], dependencies=[Depends(api_rate_limit)])
jobs = APIRouter(prefix="/jobs", tags=["jobs"])

Admin = Annotated[User, Depends(require(Permission.METRICS_READ))]
EvalReader = Annotated[User, Depends(require(Permission.EVALUATIONS_READ))]
RoutingReader = Annotated[User, Depends(require(Permission.ROUTING_READ))]


def _since(days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


@metrics.get("")
async def get_metrics(
    _u: Admin, session: SessionDep, days: Annotated[int, Query(ge=1, le=365)] = 30
) -> dict[str, Any]:
    since = _since(days)
    dur = sa.extract("epoch", Execution.completed_at - Execution.started_at)
    row = (
        await session.execute(
            sa.select(
                sa.func.count(),
                sa.func.avg(dur),
                sa.func.percentile_cont(0.95).within_group(dur),
                sa.func.coalesce(sa.func.sum(Execution.tokens_in), 0),
                sa.func.coalesce(sa.func.sum(Execution.tokens_out), 0),
                sa.func.coalesce(sa.func.sum(Execution.est_cost_usd), 0),
            ).where(Execution.created_at >= since)
        )
    ).one()
    by_status = dict(
        (
            await session.execute(
                sa.select(Execution.status, sa.func.count())
                .where(Execution.created_at >= since)
                .group_by(Execution.status)
            )
        ).all()
    )
    agents = (
        await session.execute(
            sa.select(
                AgentRun.agent,
                sa.func.count(),
                sa.func.avg(sa.extract("epoch", AgentRun.ended_at - AgentRun.started_at)),
            )
            .where(AgentRun.started_at >= since)
            .group_by(AgentRun.agent)
        )
    ).all()
    tools = (
        await session.execute(
            sa.select(
                ToolCall.tool,
                sa.func.count(),
                sa.func.sum(sa.case((ToolCall.status != "succeeded", 1), else_=0)),
                sa.func.avg(ToolCall.latency_ms),
            )
            .where(ToolCall.created_at >= since)
            .group_by(ToolCall.tool)
        )
    ).all()
    models = (
        await session.execute(
            sa.select(
                LLMCall.model,
                sa.func.count(),
                sa.func.sum(LLMCall.tokens_in),
                sa.func.sum(LLMCall.tokens_out),
                sa.func.sum(LLMCall.cost_usd),
                sa.func.sum(sa.case((LLMCall.fallback_used, 1), else_=0)),
            )
            .where(LLMCall.created_at >= since)
            .group_by(LLMCall.model)
        )
    ).all()
    guards = (
        await session.execute(
            sa.select(
                GuardrailEvent.layer, GuardrailEvent.rule, GuardrailEvent.action, sa.func.count()
            )
            .where(GuardrailEvent.created_at >= since)
            .group_by(GuardrailEvent.layer, GuardrailEvent.rule, GuardrailEvent.action)
        )
    ).all()
    daily = (
        await session.execute(
            sa.select(
                sa.func.date_trunc("day", Execution.created_at).label("d"),
                sa.func.count(),
                sa.func.sum(sa.case((Execution.status == "succeeded", 1), else_=0)),
                sa.func.coalesce(sa.func.sum(Execution.est_cost_usd), 0),
            )
            .where(Execution.created_at >= since)
            .group_by("d")
            .order_by("d")
        )
    ).all()
    dead = await session.scalar(
        sa.select(sa.func.count()).select_from(Job).where(Job.status == JobStatus.DEAD_LETTER)
    )
    latest_eval = await session.scalar(sa.select(EvalRun).order_by(EvalRun.created_at.desc()))
    total = int(row[0] or 0)
    return {
        "window_days": days,
        "executions": {
            "total": total,
            "by_status": {k.value: v for k, v in by_status.items()},
            "avg_duration_s": round(float(row[1]), 2) if row[1] else None,
            "p95_duration_s": round(float(row[2]), 2) if row[2] else None,
        },
        "tokens": {"input": int(row[3]), "output": int(row[4])},
        "estimated_cost_usd": round(float(row[5]), 6),
        "agents": [
            {"agent": a.value, "runs": n, "avg_duration_s": round(float(d), 2) if d else None}
            for a, n, d in agents
        ],
        "tools": [
            {
                "tool": t,
                "calls": n,
                "errors": int(e or 0),
                "error_rate": round(int(e or 0) / n, 4) if n else 0,
                "avg_latency_ms": round(float(lat), 1) if lat else None,
            }
            for t, n, e, lat in tools
        ],
        "models": [
            {
                "model": m,
                "calls": n,
                "tokens_in": int(ti or 0),
                "tokens_out": int(to or 0),
                "cost_usd": float(c or 0),
                "fallbacks": int(f or 0),
            }
            for m, n, ti, to, c, f in models
        ],
        "guardrails": [
            {"layer": layer.value, "rule": r, "action": a.value, "count": n}
            for layer, r, a, n in guards
        ],
        "daily": [
            {
                "date": d.date().isoformat(),
                "executions": n,
                "succeeded": int(ok or 0),
                "cost_usd": float(c),
            }
            for d, n, ok, c in daily
        ],
        "dead_letter_jobs": int(dead or 0),
        "latest_evaluation": {
            "id": str(latest_eval.id),
            "created_at": latest_eval.created_at,
            "summary": latest_eval.summary,
        }
        if latest_eval
        else None,
    }


@evaluations.get("")
async def list_evaluations(_u: EvalReader, session: SessionDep) -> list[dict[str, Any]]:
    runs = await session.scalars(sa.select(EvalRun).order_by(EvalRun.created_at.desc()).limit(50))
    return [
        {
            "id": str(r.id),
            "created_at": r.created_at,
            "mode": r.mode,
            "dataset_version": r.dataset_version,
            "git_sha": r.git_sha,
            "models": r.models,
            "summary": r.summary,
        }
        for r in runs
    ]


@evaluations.get("/{run_id}")
async def get_evaluation(run_id: uuid.UUID, _u: EvalReader, session: SessionDep) -> dict[str, Any]:
    run = await session.get(EvalRun, run_id)
    if run is None:
        raise NotFoundError("Evaluation run not found")
    results = await session.scalars(
        sa.select(EvalResult).where(EvalResult.eval_run_id == run_id).order_by(EvalResult.case_id)
    )
    return {
        "id": str(run.id),
        "summary": run.summary,
        "mode": run.mode,
        "results": [
            {
                "case_id": r.case_id,
                "passed": r.passed,
                "metrics": r.metrics,
                "execution_id": str(r.execution_id) if r.execution_id else None,
            }
            for r in results
        ],
    }


@routing.get("/performance")
async def routing_performance(
    _u: RoutingReader, session: SessionDep, container: ContainerDep
) -> dict[str, Any]:
    stats = (
        await session.execute(
            sa.select(
                RoutingDecision.mode,
                RoutingDecision.arm,
                sa.func.count(),
                sa.func.avg(RoutingDecision.reward),
                sa.func.count(RoutingDecision.reward),
            ).group_by(RoutingDecision.mode, RoutingDecision.arm)
        )
    ).all()
    shadow = (
        await session.execute(
            sa.select(RoutingDecision.arm, RoutingDecision.shadow_arm, sa.func.count())
            .where(RoutingDecision.shadow_arm.is_not(None))
            .group_by(RoutingDecision.arm, RoutingDecision.shadow_arm)
        )
    ).all()
    policies = await session.scalars(
        sa.select(RoutingPolicy).order_by(RoutingPolicy.created_at.desc()).limit(20)
    )
    sim_path = container.settings.routing_policy_path.parent.parent / "routing" / "simulation.json"
    simulation = json.loads(sim_path.read_text(encoding="utf-8")) if sim_path.exists() else None
    return {
        "mode": container.settings.routing_mode,
        "explore_epsilon": container.settings.routing_explore_epsilon,
        "decisions": [
            {
                "mode": m,
                "arm": a,
                "count": n,
                "avg_reward": round(float(r), 4) if r is not None else None,
                "rewarded": k,
            }
            for m, a, n, r, k in stats
        ],
        "shadow_agreement": [
            {"executed": a, "policy_would_choose": s, "count": n} for a, s, n in shadow
        ],
        "policies": [
            {
                "version": p.version,
                "algorithm": p.algorithm,
                "active": p.active,
                "created_at": p.created_at,
                "dataset_hash": p.dataset_hash,
                "ope": p.params.get("ope"),
            }
            for p in policies
        ],
        "simulation": simulation,
    }


@memory.get("/memory")
async def list_memory(user: CurrentUser, container: ContainerDep) -> list[dict[str, Any]]:
    return await container.memory().list_items(user.id)


@memory.delete("/memory/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(
    item_id: uuid.UUID, user: CurrentUser, container: ContainerDep, session: SessionDep
) -> Response:
    if not await container.memory().delete(user.id, item_id):
        raise NotFoundError("Memory item not found")
    await record_audit(
        session,
        action="memory.delete",
        outcome="success",
        actor_user_id=user.id,
        target=str(item_id),
    )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@memory.delete("/me/data", status_code=status.HTTP_204_NO_CONTENT)
async def delete_my_data(
    user: CurrentUser, container: ContainerDep, session: SessionDep
) -> Response:
    """Right to erasure: memory (both stores), executions (cascade), files on disk."""
    removed = await container.memory().delete(user.id)
    paths = list(
        await session.scalars(
            sa.select(UploadedFile.storage_path).where(UploadedFile.user_id == user.id)
        )
    )
    execution_ids = [
        str(x)
        for x in await session.scalars(sa.select(Execution.id).where(Execution.user_id == user.id))
    ]
    await session.execute(sa.delete(Execution).where(Execution.user_id == user.id))
    await session.execute(sa.delete(UploadedFile).where(UploadedFile.user_id == user.id))
    import shutil
    from pathlib import Path

    root = container.settings.storage_root.resolve()
    for p in paths:
        path = Path(p).resolve()
        if path.is_relative_to(root):
            path.unlink(missing_ok=True)
    # Generated artefacts live under <artifact_root>/<execution_id> (reports) and
    # <artifact_root>/charts/<execution_id> (analytics charts); remove both.
    art = container.settings.artifact_root.resolve()
    for eid in execution_ids:
        for candidate in (art / eid, art / "charts" / eid):
            d = candidate.resolve()
            if d.is_relative_to(art) and d != art and d.is_dir():
                shutil.rmtree(d, ignore_errors=True)
    await record_audit(
        session,
        action="user.erase_data",
        outcome="success",
        actor_user_id=user.id,
        detail={"memory_items": removed, "files": len(paths), "executions": len(execution_ids)},
    )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@jobs.get("/dead-letter")
async def dead_letter(_u: Admin, session: SessionDep) -> list[dict[str, Any]]:
    rows = await session.scalars(
        sa.select(Job)
        .where(Job.status == JobStatus.DEAD_LETTER)
        .order_by(Job.updated_at.desc())
        .limit(100)
    )
    return [
        {
            "id": str(j.id),
            "execution_id": str(j.execution_id),
            "kind": j.kind.value,
            "attempts": j.attempts,
            "last_error": j.last_error,
            "updated_at": j.updated_at,
        }
        for j in rows
    ]


@jobs.post("/{job_id}/requeue", status_code=status.HTTP_202_ACCEPTED)
async def requeue(
    job_id: uuid.UUID, user: Admin, container: ContainerDep, session: SessionDep
) -> dict[str, bool]:
    ok = await JobQueue(container.sessionmaker).requeue(job_id)
    if not ok:
        raise NotFoundError("No dead-letter job with that id")
    await record_audit(
        session, action="job.requeue", outcome="success", actor_user_id=user.id, target=str(job_id)
    )
    await session.commit()
    return {"requeued": True}
