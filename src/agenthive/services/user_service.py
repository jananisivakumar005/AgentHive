"""User management use cases."""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from agenthive.db.models import User
from agenthive.domain.enums import Role
from agenthive.domain.errors import AppError, ConflictError, ErrorCode, NotFoundError
from agenthive.security.passwords import hash_password, validate_password_strength
from agenthive.services.audit import record_audit


class UserService:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def get(self, user_id: uuid.UUID) -> User:
        user = await self._s.get(User, user_id)
        if user is None:
            raise NotFoundError("User not found")
        return user

    async def create(
        self, *, email: str, password: str, role: Role, actor_user_id: uuid.UUID | None
    ) -> User:
        try:
            validate_password_strength(password)
        except ValueError as exc:
            raise AppError(ErrorCode.VALIDATION, str(exc)) from exc
        user = User(email=email.strip().lower(), password_hash=hash_password(password), role=role)
        self._s.add(user)
        try:
            await self._s.flush()
        except IntegrityError as exc:
            await self._s.rollback()
            raise ConflictError("A user with this email already exists") from exc
        await record_audit(
            self._s,
            action="user.create",
            outcome="success",
            actor_user_id=actor_user_id,
            target=str(user.id),
            detail={"role": role.value},
        )
        await self._s.commit()
        return user

    async def list(self, *, limit: int, after: uuid.UUID | None) -> list[User]:
        q = sa.select(User).order_by(User.id).limit(limit)
        if after is not None:
            q = q.where(User.id > after)
        return list(await self._s.scalars(q))
