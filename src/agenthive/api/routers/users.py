"""User administration (admin only)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from agenthive.api.deps import SessionDep, api_rate_limit, require
from agenthive.api.schemas.auth import UserCreate, UserOut, UserPage
from agenthive.db.models import User
from agenthive.security.rbac import Permission
from agenthive.services.user_service import UserService

router = APIRouter(prefix="/users", tags=["users"], dependencies=[Depends(api_rate_limit)])

AdminUser = Annotated[User, Depends(require(Permission.USERS_MANAGE))]


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(body: UserCreate, admin: AdminUser, session: SessionDep) -> UserOut:
    user = await UserService(session).create(
        email=str(body.email), password=body.password, role=body.role, actor_user_id=admin.id
    )
    return UserOut.model_validate(user)


@router.get("", response_model=UserPage)
async def list_users(
    _admin: AdminUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: uuid.UUID | None = None,
) -> UserPage:
    users = await UserService(session).list(limit=limit + 1, after=cursor)
    has_more = len(users) > limit
    users = users[:limit]
    return UserPage(
        items=[UserOut.model_validate(u) for u in users],
        next_cursor=users[-1].id if has_more else None,
    )
