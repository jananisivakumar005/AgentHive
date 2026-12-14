"""Approvals, files and agent catalogue endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

import sqlalchemy as sa
from fastapi import APIRouter, Depends, File, Query, UploadFile, status

from agenthive.api.deps import ContainerDep, CurrentUser, SessionDep, api_rate_limit, require
from agenthive.api.schemas.tasks import ApprovalDecision, ApprovalOut, FileOut
from agenthive.db.models import Approval, Execution, UploadedFile, User
from agenthive.domain.enums import AgentName, ApprovalStatus
from agenthive.domain.errors import AppError, ErrorCode
from agenthive.security.permissions import AGENT_TOOLS, TOOL_REGISTRY
from agenthive.security.rbac import Permission, has_permission
from agenthive.services.files import store_upload
from agenthive.services.task_service import TaskService

approvals = APIRouter(
    prefix="/approvals", tags=["approvals"], dependencies=[Depends(api_rate_limit)]
)
files = APIRouter(prefix="/files", tags=["files"], dependencies=[Depends(api_rate_limit)])
agents = APIRouter(prefix="/agents", tags=["agents"])

Decider = Annotated[User, Depends(require(Permission.APPROVALS_DECIDE))]
Uploader = Annotated[User, Depends(require(Permission.FILES_UPLOAD))]


@approvals.get("", response_model=list[ApprovalOut])
async def list_approvals(
    user: CurrentUser,
    session: SessionDep,
    status_filter: Annotated[ApprovalStatus | None, Query(alias="status")] = None,
) -> list[ApprovalOut]:
    q = (
        sa.select(Approval)
        .join(Execution, Execution.id == Approval.execution_id)
        .order_by(Approval.created_at.desc())
        .limit(200)
    )
    if not has_permission(user.role, Permission.TASKS_READ_ALL):
        q = q.where(Execution.user_id == user.id)
    if status_filter is not None:
        q = q.where(Approval.status == status_filter)
    return [ApprovalOut.model_validate(a) for a in await session.scalars(q)]


@approvals.post("/{approval_id}", response_model=ApprovalOut)
async def decide(
    approval_id: uuid.UUID,
    body: ApprovalDecision,
    user: Decider,
    session: SessionDep,
    container: ContainerDep,
) -> ApprovalOut:
    svc = TaskService(session, container.settings, container.redis)
    approval = await svc.decide(user, approval_id, body.decision, body.reason)
    return ApprovalOut.model_validate(approval)


@files.post("", response_model=FileOut, status_code=status.HTTP_201_CREATED)
async def upload(
    user: Uploader,
    session: SessionDep,
    container: ContainerDep,
    file: Annotated[UploadFile, File()],
) -> FileOut:
    limit = container.settings.max_upload_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise AppError(ErrorCode.PAYLOAD_TOO_LARGE, f"file exceeds {limit} bytes")
    row = await store_upload(
        session,
        user_id=user.id,
        filename=file.filename or "upload",
        data=data,
        root=container.settings.storage_root,
        max_bytes=limit,
    )
    return FileOut.model_validate(row)


@files.get("", response_model=list[FileOut])
async def list_files(user: CurrentUser, session: SessionDep) -> list[FileOut]:
    rows = await session.scalars(
        sa.select(UploadedFile)
        .where(UploadedFile.user_id == user.id)
        .order_by(UploadedFile.created_at.desc())
        .limit(200)
    )
    return [FileOut.model_validate(r) for r in rows]


@agents.get("")
async def list_agents(_user: CurrentUser) -> list[dict[str, object]]:
    descriptions = {
        AgentName.SUPERVISOR: "Classifies the objective and produces a validated plan.",
        AgentName.RESEARCH: "Searches approved web sources and cites them.",
        AgentName.DATA_ANALYST: "Analyses uploaded files with deterministic statistics.",
        AgentName.DATABASE: "Answers questions with validated, read-only SQL.",
        AgentName.CRITIC: "Verifies evidence, numbers and URLs; requests revisions.",
        AgentName.REPORT: "Writes the evidence-locked report.",
    }
    return [
        {
            "name": a.value,
            "description": descriptions[a],
            "tools": [
                {"name": t, "server": TOOL_REGISTRY[t][0], "scope": TOOL_REGISTRY[t][1]}
                for t in sorted(AGENT_TOOLS[a])
            ],
        }
        for a in AgentName
    ]
