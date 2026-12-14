"""Task endpoints (blueprint §18)."""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from fastapi.responses import FileResponse, PlainTextResponse
from sse_starlette.sse import EventSourceResponse

from agenthive.api.deps import ContainerDep, CurrentUser, SessionDep, api_rate_limit, require
from agenthive.api.schemas.tasks import (
    FeedbackIn,
    SubtaskOut,
    TaskAccepted,
    TaskCreate,
    TaskDetail,
    TaskPage,
    TaskStatus,
    TaskSummary,
)
from agenthive.db.models import (
    AgentRun,
    Approval,
    Evidence,
    Execution,
    GuardrailEvent,
    LLMCall,
    Report,
    Subtask,
    ToolCall,
    User,
)
from agenthive.domain.errors import AppError, ErrorCode, NotFoundError
from agenthive.execution.events import EventPublisher
from agenthive.security.rbac import Permission, has_permission
from agenthive.services.task_service import TERMINAL, TaskService

router = APIRouter(prefix="/tasks", tags=["tasks"], dependencies=[Depends(api_rate_limit)])

_IDEM = re.compile(r"^[A-Za-z0-9_.:-]{8,128}$")
Creator = Annotated[User, Depends(require(Permission.TASKS_CREATE))]


def _svc(session: SessionDep, container: ContainerDep) -> TaskService:
    return TaskService(session, container.settings, container.redis)


Svc = Annotated[TaskService, Depends(_svc)]


@router.post("", response_model=TaskAccepted, status_code=status.HTTP_202_ACCEPTED)
async def submit(
    body: TaskCreate,
    user: Creator,
    svc: Svc,
    response: Response,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> TaskAccepted:
    if idempotency_key is not None and not _IDEM.match(idempotency_key):
        raise AppError(ErrorCode.VALIDATION, "Idempotency-Key must be 8-128 safe characters")
    exe, warnings, duplicate = await svc.submit(user, body, idempotency_key)
    response.headers["Location"] = f"/api/v1/tasks/{exe.id}"
    return TaskAccepted(task_id=exe.id, status=exe.status, warnings=warnings, duplicate=duplicate)


@router.get("", response_model=TaskPage)
async def list_tasks(
    user: CurrentUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
    all_users: bool = False,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
) -> TaskPage:
    q = sa.select(Execution).order_by(Execution.created_at.desc(), Execution.id.desc())
    if not (all_users and has_permission(user.role, Permission.TASKS_READ_ALL)):
        q = q.where(Execution.user_id == user.id)
    if status_filter:
        q = q.where(Execution.status == status_filter)
    if cursor:
        try:
            ts, cid = cursor.split("|", 1)
            q = q.where(
                sa.tuple_(Execution.created_at, Execution.id)
                < sa.tuple_(sa.literal(datetime.fromisoformat(ts)), sa.literal(uuid.UUID(cid)))
            )
        except ValueError as exc:
            raise AppError(ErrorCode.VALIDATION, "invalid cursor") from exc
    rows = list(await session.scalars(q.limit(limit + 1)))
    nxt = None
    if len(rows) > limit:
        rows = rows[:limit]
        nxt = f"{rows[-1].created_at.isoformat()}|{rows[-1].id}"
    return TaskPage(items=[TaskSummary.model_validate(r) for r in rows], next_cursor=nxt)


@router.get("/{task_id}", response_model=TaskDetail)
async def get_task(
    task_id: uuid.UUID, user: CurrentUser, svc: Svc, session: SessionDep
) -> TaskDetail:
    exe = await svc.get_visible(user, task_id)
    subs = await session.scalars(
        sa.select(Subtask).where(Subtask.execution_id == exe.id).order_by(Subtask.key)
    )
    detail = TaskDetail.model_validate(exe)
    detail.subtasks = [SubtaskOut.model_validate(s) for s in subs]
    return detail


@router.get("/{task_id}/status", response_model=TaskStatus)
async def task_status(
    task_id: uuid.UUID, user: CurrentUser, svc: Svc, session: SessionDep
) -> TaskStatus:
    exe = await svc.get_visible(user, task_id)
    subs = {
        s.key: s.status.value
        for s in await session.scalars(sa.select(Subtask).where(Subtask.execution_id == exe.id))
    }
    done = sum(v in ("succeeded", "skipped", "failed") for v in subs.values())
    progress = 1.0 if exe.status in TERMINAL else (done / len(subs) * 0.9 if subs else 0.05)
    return TaskStatus(id=exe.id, status=exe.status, subtasks=subs, progress=round(progress, 3))


@router.get("/{task_id}/trace")
async def task_trace(
    task_id: uuid.UUID, user: CurrentUser, svc: Svc, session: SessionDep
) -> dict[str, Any]:
    """Execution trace: plans, runs, tool calls, model call metadata, guardrails.
    Never contains model reasoning; prompt/response bodies are not stored here."""
    exe = await svc.get_visible(user, task_id)

    async def rows(model: Any, order: Any) -> list[Any]:
        return list(
            await session.scalars(
                sa.select(model).where(model.execution_id == exe.id).order_by(order)
            )
        )

    subtask_keys = {s.id: s.key for s in await rows(Subtask, Subtask.key)}
    return {
        "execution_id": str(exe.id),
        "status": exe.status.value,
        "plan": exe.plan,
        "routing": (exe.final_result or {}).get("arm"),
        "agent_runs": [
            {
                "id": str(r.id),
                "agent": r.agent.value,
                "subtask": subtask_keys.get(r.subtask_id),
                "attempt": r.attempt,
                "status": r.status.value,
                "summary": r.summary,
                "started_at": r.started_at,
                "ended_at": r.ended_at,
            }
            for r in await rows(AgentRun, AgentRun.started_at)
        ],
        "tool_calls": [
            {
                "id": str(t.id),
                "agent_run_id": str(t.agent_run_id) if t.agent_run_id else None,
                "server": t.server,
                "tool": t.tool,
                "status": t.status.value,
                "error_code": t.error_code,
                "latency_ms": t.latency_ms,
                "args": t.args_redacted,
                "created_at": t.created_at,
            }
            for t in await rows(ToolCall, ToolCall.created_at)
        ],
        "llm_calls": [
            {
                "agent_run_id": str(c.agent_run_id) if c.agent_run_id else None,
                "provider": c.provider,
                "model": c.model,
                "tokens_in": c.tokens_in,
                "tokens_out": c.tokens_out,
                "cost_usd": float(c.cost_usd),
                "latency_ms": c.latency_ms,
                "fallback_used": c.fallback_used,
                "created_at": c.created_at,
            }
            for c in await rows(LLMCall, LLMCall.created_at)
        ],
        "evidence": [
            {
                "id": e.id,
                "kind": e.kind.value,
                "source_ref": e.source_ref,
                "untrusted": e.untrusted,
                "created_at": e.created_at,
            }
            for e in await rows(Evidence, Evidence.created_at)
        ],
        "guardrail_events": [
            {
                "layer": g.layer.value,
                "rule": g.rule,
                "action": g.action.value,
                "detail": g.detail_redacted,
                "created_at": g.created_at,
            }
            for g in await rows(GuardrailEvent, GuardrailEvent.created_at)
        ],
        "approvals": [
            {
                "id": str(a.id),
                "action": a.action,
                "status": a.status.value,
                "created_at": a.created_at,
                "decided_at": a.decided_at,
            }
            for a in await rows(Approval, Approval.created_at)
        ],
    }


@router.get("/{task_id}/events")
async def task_events(
    task_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    svc: Svc,
    container: ContainerDep,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> EventSourceResponse:
    """Server-sent events with replay from ``Last-Event-ID`` (Redis Streams)."""
    exe = await svc.get_visible(user, task_id)
    publisher = EventPublisher(container.redis)
    start = last_event_id if last_event_id and re.fullmatch(r"\d+-\d+", last_event_id) else "0"

    async def gen() -> AsyncIterator[dict[str, str]]:
        cursor = start
        while not await request.is_disconnected():
            events = await publisher.read(exe.id, cursor, block_ms=10000)
            for eid, event in events:
                cursor = eid
                yield {"id": eid, "event": event["type"], "data": json.dumps(event)}
                if event["type"] == "completed":
                    return
            if not events:
                yield {"event": "ping", "data": "{}"}
                await asyncio.sleep(0)

    return EventSourceResponse(gen(), ping=15)


@router.get("/{task_id}/report", response_model=None)
async def task_report(
    task_id: uuid.UUID,
    user: CurrentUser,
    svc: Svc,
    session: SessionDep,
    container: ContainerDep,
    fmt: Annotated[str, Query(alias="format", pattern="^(md|pdf|json|html)$")] = "md",
) -> Response:
    exe = await svc.get_visible(user, task_id)
    rep = await session.scalar(sa.select(Report).where(Report.execution_id == exe.id))
    if rep is None:
        raise NotFoundError("Report not available")
    root = container.settings.artifact_root.resolve()
    md_path = Path(rep.md_path).resolve()
    if not md_path.is_relative_to(root):
        raise NotFoundError("Report not available")
    if fmt == "pdf":
        if not rep.pdf_path:
            raise NotFoundError("PDF not available for this report")
        pdf = Path(rep.pdf_path).resolve()
        if not pdf.is_relative_to(root) or not pdf.exists():
            raise NotFoundError("PDF not available for this report")
        return FileResponse(
            pdf, media_type="application/pdf", filename=f"agenthive-report-{exe.id}.pdf"
        )
    markdown = md_path.read_text(encoding="utf-8")
    if fmt == "html":
        from fastapi.responses import HTMLResponse

        from agenthive.reporting.render import body_html

        return HTMLResponse(
            body_html(markdown),
            headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"},
        )
    if fmt == "json":
        from fastapi.responses import JSONResponse

        return JSONResponse(
            {
                "execution_id": str(exe.id),
                "markdown": markdown,
                "evidence_map": rep.evidence_map,
                "has_pdf": bool(rep.pdf_path),
                "final_result": exe.final_result,
            }
        )
    return PlainTextResponse(markdown, media_type="text/markdown; charset=utf-8")


@router.post("/{task_id}/cancel", response_model=TaskStatus)
async def cancel(task_id: uuid.UUID, user: CurrentUser, svc: Svc) -> TaskStatus:
    exe = await svc.cancel(user, task_id)
    return TaskStatus(id=exe.id, status=exe.status, subtasks={}, progress=0)


@router.post("/{task_id}/feedback", status_code=status.HTTP_204_NO_CONTENT)
async def feedback(task_id: uuid.UUID, body: FeedbackIn, user: CurrentUser, svc: Svc) -> Response:
    await svc.feedback(user, task_id, body.rating, list(body.labels), body.comment)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
