"""End-to-end auth behaviour against real PostgreSQL + Redis."""

from __future__ import annotations

import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from agenthive.config import Settings
from agenthive.db.models import AuditLog, RefreshToken, User
from agenthive.domain.enums import Role
from tests.integration.helpers import INTEGRATION, PASSWORD, bearer, login, make_user

pytestmark = INTEGRATION


async def test_login_returns_access_token_and_httponly_refresh_cookie(
    client: AsyncClient, session: AsyncSession, settings: Settings
) -> None:
    await make_user(session, "ana@example.com")
    r = await client.post(
        "/api/v1/auth/login", json={"email": "ANA@example.com", "password": PASSWORD}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer" and body["access_token"]
    cookie = r.headers["set-cookie"]
    assert settings.refresh_cookie_name in cookie
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert f"Path={settings.refresh_cookie_path}" in cookie


async def test_bad_password_and_unknown_user_are_indistinguishable(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "ana@example.com")
    r1 = await client.post(
        "/api/v1/auth/login", json={"email": "ana@example.com", "password": "wrong-password"}
    )
    r2 = await client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "wrong-password"}
    )
    assert r1.status_code == r2.status_code == 401
    assert r1.json()["detail"] == r2.json()["detail"]
    assert r1.headers["content-type"] == "application/problem+json"
    failures = await session.scalar(
        sa.select(sa.func.count())
        .select_from(AuditLog)
        .where(AuditLog.action == "auth.login", AuditLog.outcome == "failure")
    )
    assert failures == 2


async def test_inactive_user_cannot_login_or_use_existing_token(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "ana@example.com")
    token = await login(client, "ana@example.com")
    await session.execute(sa.update(User).values(active=False))
    await session.commit()
    assert (await client.get("/api/v1/auth/me", headers=bearer(token))).status_code == 401
    r = await client.post(
        "/api/v1/auth/login", json={"email": "ana@example.com", "password": PASSWORD}
    )
    assert r.status_code == 401


async def test_login_is_rate_limited_per_account(
    client: AsyncClient, session: AsyncSession, settings: Settings
) -> None:
    await make_user(session, "ana@example.com")
    for _ in range(settings.login_rate_limit):
        await client.post(
            "/api/v1/auth/login", json={"email": "ana@example.com", "password": "nope-nope"}
        )
    r = await client.post(
        "/api/v1/auth/login", json={"email": "ana@example.com", "password": PASSWORD}
    )
    assert r.status_code == 429
    assert int(r.headers["retry-after"]) > 0
    assert r.json()["code"] == "RATE_LIMITED"


async def test_me_requires_valid_bearer(client: AsyncClient, session: AsyncSession) -> None:
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    r = await client.get("/api/v1/auth/me", headers=bearer("not.a.jwt"))
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"
    await make_user(session, "ana@example.com")
    token = await login(client, "ana@example.com")
    me = await client.get("/api/v1/auth/me", headers=bearer(token))
    assert me.status_code == 200
    assert me.json()["email"] == "ana@example.com" and me.json()["role"] == "analyst"


async def test_refresh_rotates_token(
    client: AsyncClient, session: AsyncSession, settings: Settings
) -> None:
    await make_user(session, "ana@example.com")
    await login(client, "ana@example.com")
    first = client.cookies.get(settings.refresh_cookie_name)
    r = await client.post("/api/v1/auth/refresh")
    assert r.status_code == 200 and r.json()["access_token"]
    second = client.cookies.get(settings.refresh_cookie_name)
    assert first and second and first != second
    rows = list(await session.scalars(sa.select(RefreshToken)))
    assert len(rows) == 2
    assert sum(1 for t in rows if t.revoked_at is None) == 1


async def test_refresh_token_reuse_revokes_whole_family(
    client: AsyncClient, session: AsyncSession, settings: Settings
) -> None:
    await make_user(session, "ana@example.com")
    await login(client, "ana@example.com")
    stolen = client.cookies.get(settings.refresh_cookie_name)
    assert (await client.post("/api/v1/auth/refresh")).status_code == 200
    legit = client.cookies.get(settings.refresh_cookie_name)

    # Attacker replays the already-rotated token.
    client.cookies.set(settings.refresh_cookie_name, stolen or "", path="/api/v1/auth")
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401

    # The legitimate user's newer token is now dead too.
    client.cookies.set(settings.refresh_cookie_name, legit or "", path="/api/v1/auth")
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401
    active = await session.scalar(
        sa.select(sa.func.count())
        .select_from(RefreshToken)
        .where(RefreshToken.revoked_at.is_(None))
    )
    assert active == 0


async def test_logout_revokes_refresh(
    client: AsyncClient, session: AsyncSession, settings: Settings
) -> None:
    await make_user(session, "ana@example.com")
    await login(client, "ana@example.com")
    token = client.cookies.get(settings.refresh_cookie_name)
    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    client.cookies.set(settings.refresh_cookie_name, token or "", path="/api/v1/auth")
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401


async def test_rbac_only_admin_manages_users(client: AsyncClient, session: AsyncSession) -> None:
    await make_user(session, "admin@example.com", Role.ADMIN)
    await make_user(session, "ana@example.com", Role.ANALYST)
    analyst = await login(client, "ana@example.com")
    admin = await login(client, "admin@example.com")
    new = {"email": "vic@example.com", "password": "Another-Str0ng-pass", "role": "viewer"}

    r = await client.post("/api/v1/users", json=new, headers=bearer(analyst))
    assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN"

    r = await client.post("/api/v1/users", json=new, headers=bearer(admin))
    assert r.status_code == 201 and r.json()["role"] == "viewer"
    assert "password" not in r.text and "password_hash" not in r.text

    r = await client.post("/api/v1/users", json=new, headers=bearer(admin))
    assert r.status_code == 409


async def test_weak_password_rejected_without_echoing_it(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "admin@example.com", Role.ADMIN)
    admin = await login(client, "admin@example.com")
    r = await client.post(
        "/api/v1/users",
        headers=bearer(admin),
        json={"email": "x@example.com", "password": "short", "role": "viewer"},
    )
    assert r.status_code == 422
    assert "short" not in r.text  # submitted values are never reflected back


async def test_list_users_cursor_pagination(client: AsyncClient, session: AsyncSession) -> None:
    await make_user(session, "admin@example.com", Role.ADMIN)
    for i in range(4):
        await make_user(session, f"u{i}@example.com")
    admin = await login(client, "admin@example.com")
    seen: list[str] = []
    cursor = None
    while True:
        params = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        r = await client.get("/api/v1/users", params=params, headers=bearer(admin))
        assert r.status_code == 200
        page = r.json()
        seen += [u["email"] for u in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert len(seen) == 5 and len(set(seen)) == 5
