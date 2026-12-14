from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
import pytest

from agenthive.domain.enums import Role
from agenthive.domain.errors import AuthError
from agenthive.security.keys import generate_pair, load_private_key, load_public_key
from agenthive.security.passwords import (
    hash_password,
    validate_password_strength,
    verify_password,
    verify_password_or_dummy,
)
from agenthive.security.rbac import ROLE_PERMISSIONS, Permission, has_permission
from agenthive.security.tokens import TokenService, hash_refresh_token, new_refresh_token


@pytest.fixture
def tokens(key_dir: Path) -> TokenService:
    return TokenService(
        load_private_key(key_dir / "jwt_private.pem"),
        load_public_key(key_dir / "jwt_public.pem"),
        issuer="agenthive",
        audience="agenthive-api",
        access_ttl_seconds=900,
    )


# --- passwords ---------------------------------------------------------------


def test_password_hash_roundtrip() -> None:
    h = hash_password("Correct-Horse-9-battery")
    assert h.startswith("$argon2id$")
    assert verify_password(h, "Correct-Horse-9-battery")
    assert not verify_password(h, "correct-horse-9-battery")


def test_dummy_path_never_succeeds() -> None:
    assert verify_password_or_dummy(None, "anything") is False


def test_verify_handles_garbage_hash() -> None:
    assert verify_password("not-a-hash", "x") is False


@pytest.mark.parametrize("pw", ["short1A!", "alllowercaseletters", "a" * 300])
def test_weak_passwords_rejected(pw: str) -> None:
    with pytest.raises(ValueError):
        validate_password_strength(pw)


def test_strong_password_accepted() -> None:
    validate_password_strength("Correct-Horse-9-battery")


# --- tokens ------------------------------------------------------------------


def test_access_token_roundtrip(tokens: TokenService) -> None:
    uid = uuid.uuid4()
    tok, exp = tokens.issue_access_token(uid, Role.ANALYST)
    claims = tokens.verify_access_token(tok)
    assert claims.user_id == uid and claims.role is Role.ANALYST
    assert abs((claims.expires_at - exp).total_seconds()) < 1


def test_expired_token_rejected(tokens: TokenService) -> None:
    tok, _ = tokens.issue_access_token(
        uuid.uuid4(), Role.ADMIN, now=datetime.now(UTC) - timedelta(hours=1)
    )
    with pytest.raises(AuthError):
        tokens.verify_access_token(tok)


def test_tampered_token_rejected(tokens: TokenService) -> None:
    tok, _ = tokens.issue_access_token(uuid.uuid4(), Role.VIEWER)
    header, payload, sig = tok.split(".")
    forged_payload = jwt.utils.base64url_encode(
        jwt.utils.base64url_decode(payload).replace(b'"viewer"', b'"admin"')
    ).decode()
    with pytest.raises(AuthError):
        tokens.verify_access_token(f"{header}.{forged_payload}.{sig}")


def test_alg_none_and_hs256_confusion_rejected(tokens: TokenService, key_dir: Path) -> None:
    claims = {
        "sub": str(uuid.uuid4()),
        "role": "admin",
        "typ": "access",
        "jti": "x",
        "iss": "agenthive",
        "aud": "agenthive-api",
        "iat": int(datetime.now(UTC).timestamp()),
        "nbf": int(datetime.now(UTC).timestamp()),
        "exp": int((datetime.now(UTC) + timedelta(minutes=5)).timestamp()),
    }
    unsigned = jwt.encode(claims, key=None, algorithm="none")
    with pytest.raises(AuthError):
        tokens.verify_access_token(unsigned)
    # Classic confusion: sign with HMAC using the *public key* bytes as secret.
    pub = (key_dir / "jwt_public.pem").read_bytes()
    try:
        hs = jwt.encode(claims, pub, algorithm="HS256")
    except jwt.InvalidKeyError:
        return  # PyJWT itself refuses PEM keys as HMAC secrets: also safe
    with pytest.raises(AuthError):
        tokens.verify_access_token(hs)


def test_wrong_audience_rejected(key_dir: Path) -> None:
    priv, pub = (
        load_private_key(key_dir / "jwt_private.pem"),
        load_public_key(key_dir / "jwt_public.pem"),
    )
    other = TokenService(
        priv, pub, issuer="agenthive", audience="mcp-database", access_ttl_seconds=60
    )
    api = TokenService(
        None, pub, issuer="agenthive", audience="agenthive-api", access_ttl_seconds=60
    )
    tok, _ = other.issue_access_token(uuid.uuid4(), Role.ADMIN)
    with pytest.raises(AuthError):
        api.verify_access_token(tok)


def test_token_signed_by_other_key_rejected(tokens: TokenService, tmp_path: Path) -> None:
    generate_pair(tmp_path, "evil")
    evil = TokenService(
        load_private_key(tmp_path / "evil_private.pem"),
        load_public_key(tmp_path / "evil_public.pem"),
        issuer="agenthive",
        audience="agenthive-api",
        access_ttl_seconds=60,
    )
    tok, _ = evil.issue_access_token(uuid.uuid4(), Role.ADMIN)
    with pytest.raises(AuthError):
        tokens.verify_access_token(tok)


def test_verify_only_service_cannot_issue(key_dir: Path) -> None:
    svc = TokenService(
        None,
        load_public_key(key_dir / "jwt_public.pem"),
        issuer="i",
        audience="a",
        access_ttl_seconds=60,
    )
    with pytest.raises(RuntimeError):
        svc.issue_access_token(uuid.uuid4(), Role.ADMIN)


def test_refresh_tokens_random_and_hashed() -> None:
    t1, h1 = new_refresh_token()
    t2, h2 = new_refresh_token()
    assert t1 != t2 and h1 != h2 and len(t1) >= 43
    assert hash_refresh_token(t1) == h1 and t1 not in h1


def test_private_key_file_permissions(tmp_path: Path) -> None:
    generate_pair(tmp_path, "k")
    assert (tmp_path / "k_private.pem").stat().st_mode & 0o077 == 0
    assert generate_pair(tmp_path, "k") is False  # never silently overwrites


# --- RBAC --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("role", "permission", "allowed"),
    [
        (Role.VIEWER, Permission.TASKS_READ_OWN, True),
        (Role.VIEWER, Permission.TASKS_CREATE, False),
        (Role.VIEWER, Permission.DB_QUERY, False),
        (Role.ANALYST, Permission.TASKS_CREATE, True),
        (Role.ANALYST, Permission.APPROVALS_DECIDE, True),
        (Role.ANALYST, Permission.USERS_MANAGE, False),
        (Role.ANALYST, Permission.METRICS_READ, False),
        (Role.ADMIN, Permission.USERS_MANAGE, True),
        (Role.ADMIN, Permission.ROUTING_READ, True),
    ],
)
def test_permission_matrix(role: Role, permission: Permission, allowed: bool) -> None:
    assert has_permission(role, permission) is allowed


def test_roles_are_strictly_nested() -> None:
    assert (
        ROLE_PERMISSIONS[Role.VIEWER]
        < ROLE_PERMISSIONS[Role.ANALYST]
        < ROLE_PERMISSIONS[Role.ADMIN]
    )


def test_permission_matrix_is_immutable() -> None:
    with pytest.raises(TypeError):
        ROLE_PERMISSIONS[Role.VIEWER] = frozenset(Permission)  # type: ignore[index]
