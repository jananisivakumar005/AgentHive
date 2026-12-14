"""Authentication use cases: login, refresh-token rotation, logout.

Refresh rotation with reuse detection
-------------------------------------
Each refresh consumes the presented token and issues a new one in the same
*family*. If a token that was already rotated is presented again, someone is
replaying a stolen token: the whole family is revoked, logging out both the
attacker and the legitimate user (who must log in again).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from agenthive.db.models import RefreshToken, User
from agenthive.domain.errors import AuthError
from agenthive.logging_config import get_logger
from agenthive.security.passwords import hash_password, needs_rehash, verify_password_or_dummy
from agenthive.security.tokens import TokenService, hash_refresh_token, new_refresh_token
from agenthive.services.audit import record_audit

log = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class IssuedTokens:
    access_token: str
    access_expires_at: datetime
    refresh_token: str
    refresh_expires_at: datetime
    user: User


@dataclass(frozen=True, slots=True)
class ClientInfo:
    ip: str | None
    user_agent: str | None


class AuthService:
    def __init__(
        self, session: AsyncSession, tokens: TokenService, *, refresh_ttl_seconds: int
    ) -> None:
        self._s = session
        self._tokens = tokens
        self._refresh_ttl = timedelta(seconds=refresh_ttl_seconds)

    async def login(self, email: str, password: str, client: ClientInfo) -> IssuedTokens:
        user = await self._s.scalar(sa.select(User).where(User.email == email))
        ok = verify_password_or_dummy(user.password_hash if user else None, password)
        if user is None or not ok or not user.active:
            await record_audit(
                self._s,
                action="auth.login",
                outcome="failure",
                actor_user_id=user.id if user else None,
                ip=client.ip,
                detail={"reason": "inactive" if user and ok else "bad_credentials"},
            )
            await self._s.commit()
            raise AuthError("Invalid email or password")

        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)

        issued = await self._issue(user, family_id=uuid.uuid4(), client=client)
        await record_audit(
            self._s, action="auth.login", outcome="success", actor_user_id=user.id, ip=client.ip
        )
        await self._s.commit()
        return issued

    async def refresh(self, presented: str, client: ClientInfo) -> IssuedTokens:
        now = datetime.now(UTC)
        row = await self._s.scalar(
            sa.select(RefreshToken)
            .where(RefreshToken.token_hash == hash_refresh_token(presented))
            .with_for_update()  # serialise concurrent refreshes of the same token
        )
        if row is None:
            raise AuthError()

        if row.revoked_at is not None:
            # Reuse of a rotated/revoked token => revoke the entire family.
            await self._revoke_family(row.family_id, now)
            await record_audit(
                self._s,
                action="auth.refresh_reuse",
                outcome="blocked",
                actor_user_id=row.user_id,
                ip=client.ip,
                detail={"family_id": str(row.family_id)},
            )
            await self._s.commit()
            log.warning("auth.refresh_token_reuse_detected", family_id=str(row.family_id))
            raise AuthError()

        if row.expires_at <= now:
            raise AuthError()

        user = await self._s.get(User, row.user_id)
        if user is None or not user.active:
            await self._revoke_family(row.family_id, now)
            await self._s.commit()
            raise AuthError()

        issued = await self._issue(user, family_id=row.family_id, client=client)
        new_row_id = await self._s.scalar(
            sa.select(RefreshToken.id).where(
                RefreshToken.token_hash == hash_refresh_token(issued.refresh_token)
            )
        )
        row.revoked_at = now
        row.replaced_by = new_row_id
        await self._s.commit()
        return issued

    async def logout(self, presented: str | None, client: ClientInfo) -> None:
        if not presented:
            return
        row = await self._s.scalar(
            sa.select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(presented))
        )
        if row is None:
            return
        await self._revoke_family(row.family_id, datetime.now(UTC))
        await record_audit(
            self._s,
            action="auth.logout",
            outcome="success",
            actor_user_id=row.user_id,
            ip=client.ip,
        )
        await self._s.commit()

    async def _issue(self, user: User, *, family_id: uuid.UUID, client: ClientInfo) -> IssuedTokens:
        access, access_exp = self._tokens.issue_access_token(user.id, user.role)
        refresh, refresh_hash = new_refresh_token()
        refresh_exp = datetime.now(UTC) + self._refresh_ttl
        self._s.add(
            RefreshToken(
                user_id=user.id,
                family_id=family_id,
                token_hash=refresh_hash,
                expires_at=refresh_exp,
                user_agent=(client.user_agent or "")[:256] or None,
                ip=client.ip,
            )
        )
        await self._s.flush()
        return IssuedTokens(access, access_exp, refresh, refresh_exp, user)

    async def _revoke_family(self, family_id: uuid.UUID, now: datetime) -> None:
        await self._s.execute(
            sa.update(RefreshToken)
            .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
