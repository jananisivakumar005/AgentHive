"""FastAPI dependencies: container, DB session, current user, permissions."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from agenthive.api.container import Container
from agenthive.db.models import User
from agenthive.domain.errors import AuthError, ForbiddenError
from agenthive.security.rbac import Permission, has_permission

_bearer = HTTPBearer(auto_error=False)


def get_container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container


ContainerDep = Annotated[Container, Depends(get_container)]


async def get_session(container: ContainerDep) -> AsyncIterator[AsyncSession]:
    async with container.sessionmaker() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


SessionDep = Annotated[AsyncSession, Depends(get_session)]


def client_ip(request: Request) -> str | None:
    # Correct behind a proxy only when uvicorn runs with --proxy-headers and a
    # restricted --forwarded-allow-ips (see docker-compose / blueprint §24).
    return request.client.host if request.client else None


async def get_current_user(
    container: ContainerDep,
    session: SessionDep,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if creds is None or creds.scheme.lower() != "bearer":
        raise AuthError("Missing bearer token")
    claims = container.tokens.verify_access_token(creds.credentials)
    # DB lookup on every request: deactivation and role changes take effect
    # immediately instead of waiting for the access token to expire.
    user = await session.get(User, claims.user_id)
    if user is None or not user.active:
        raise AuthError()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def api_rate_limit(request: Request, user: CurrentUser, container: ContainerDep) -> None:
    s = container.settings
    await container.rate_limiter.enforce(
        f"api:{user.id}",
        limit=s.api_rate_limit,
        window_seconds=s.api_rate_window_seconds,
        fail_closed=False,
    )


def require(permission: Permission) -> Callable[[User], Awaitable[User]]:
    """Dependency factory: ``Depends(require(Permission.X))``."""

    async def _check(user: CurrentUser) -> User:
        if not has_permission(user.role, permission):
            raise ForbiddenError()
        return user

    return _check
