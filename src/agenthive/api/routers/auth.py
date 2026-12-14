"""Authentication endpoints.

The access token is returned in the JSON body (kept in memory by the SPA). The
refresh token goes in an httpOnly, SameSite=Strict cookie scoped to the auth
path, so JavaScript (and therefore XSS) cannot read it and other sites cannot
send it (CSRF).
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Request, Response, status

from agenthive.api.deps import ContainerDep, CurrentUser, SessionDep, client_ip
from agenthive.api.schemas.auth import LoginRequest, TokenResponse, UserOut
from agenthive.domain.errors import AuthError
from agenthive.services.auth_service import AuthService, ClientInfo, IssuedTokens

router = APIRouter(prefix="/auth", tags=["auth"])


def _client(request: Request) -> ClientInfo:
    return ClientInfo(ip=client_ip(request), user_agent=request.headers.get("user-agent"))


def _set_refresh_cookie(
    response: Response, container: ContainerDep, token: str, expires_at: datetime
) -> None:
    s = container.settings
    response.set_cookie(
        key=s.refresh_cookie_name,
        value=token,
        expires=expires_at,
        path=s.refresh_cookie_path,
        httponly=True,
        secure=s.refresh_cookie_secure,
        samesite="strict",
    )


def _token_response(
    response: Response, container: ContainerDep, issued: IssuedTokens
) -> TokenResponse:
    _set_refresh_cookie(response, container, issued.refresh_token, issued.refresh_expires_at)
    return TokenResponse(access_token=issued.access_token, expires_at=issued.access_expires_at)


def _service(session: SessionDep, container: ContainerDep) -> AuthService:
    return AuthService(
        session, container.tokens, refresh_ttl_seconds=container.settings.refresh_token_ttl_seconds
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    container: ContainerDep,
) -> TokenResponse:
    s = container.settings
    ip = client_ip(request) or "unknown"
    # Two limits: per IP (spraying) and per account (targeted guessing). Fail closed.
    await container.rate_limiter.enforce(
        f"login:ip:{ip}",
        limit=s.login_rate_limit * 3,
        window_seconds=s.login_rate_window_seconds,
        fail_closed=True,
    )
    await container.rate_limiter.enforce(
        f"login:acct:{str(body.email).lower()}",
        limit=s.login_rate_limit,
        window_seconds=s.login_rate_window_seconds,
        fail_closed=True,
    )
    issued = await _service(session, container).login(
        str(body.email).lower(), body.password, _client(request)
    )
    return _token_response(response, container, issued)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    request: Request, response: Response, session: SessionDep, container: ContainerDep
) -> TokenResponse:
    token = request.cookies.get(container.settings.refresh_cookie_name)
    if not token:
        raise AuthError("Missing refresh token")
    issued = await _service(session, container).refresh(token, _client(request))
    return _token_response(response, container, issued)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request, response: Response, session: SessionDep, container: ContainerDep
) -> Response:
    s = container.settings
    await _service(session, container).logout(
        request.cookies.get(s.refresh_cookie_name), _client(request)
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    response.delete_cookie(
        s.refresh_cookie_name,
        path=s.refresh_cookie_path,
        secure=s.refresh_cookie_secure,
        httponly=True,
        samesite="strict",
    )
    return response


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
