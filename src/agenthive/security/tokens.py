"""Access tokens (EdDSA JWT) and opaque refresh tokens.

Access tokens are short-lived, stateless JWTs. Refresh tokens are random
opaque strings; only their SHA-256 hash is stored, so a database leak does not
yield usable refresh tokens.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from agenthive.domain.enums import Role
from agenthive.domain.errors import AuthError

ALGORITHM = "EdDSA"
_LEEWAY_SECONDS = 10


@dataclass(frozen=True, slots=True)
class AccessClaims:
    user_id: uuid.UUID
    role: Role
    jti: str
    expires_at: datetime


class TokenService:
    def __init__(
        self,
        private_key: Ed25519PrivateKey | None,
        public_key: Ed25519PublicKey,
        *,
        issuer: str,
        audience: str,
        access_ttl_seconds: int,
    ) -> None:
        self._private_key = private_key
        self._public_key = public_key
        self._issuer = issuer
        self._audience = audience
        self._ttl = timedelta(seconds=access_ttl_seconds)

    def issue_access_token(
        self, user_id: uuid.UUID, role: Role, *, now: datetime | None = None
    ) -> tuple[str, datetime]:
        if self._private_key is None:
            raise RuntimeError("this TokenService is verify-only")
        now = now or datetime.now(UTC)
        exp = now + self._ttl
        claims = {
            "iss": self._issuer,
            "aud": self._audience,
            "sub": str(user_id),
            "role": role.value,
            "typ": "access",
            "iat": int(now.timestamp()),
            "nbf": int(now.timestamp()),
            "exp": int(exp.timestamp()),
            "jti": uuid.uuid4().hex,
        }
        return jwt.encode(claims, self._private_key, algorithm=ALGORITHM), exp

    def verify_access_token(self, token: str) -> AccessClaims:
        try:
            claims = jwt.decode(
                token,
                self._public_key,
                algorithms=[ALGORITHM],  # pinned: rejects "none"/HS256 confusion attacks
                audience=self._audience,
                issuer=self._issuer,
                leeway=_LEEWAY_SECONDS,
                options={"require": ["exp", "iat", "nbf", "sub", "jti", "aud", "iss"]},
            )
        except jwt.PyJWTError as exc:
            raise AuthError() from exc
        if claims.get("typ") != "access":
            raise AuthError()
        try:
            return AccessClaims(
                user_id=uuid.UUID(claims["sub"]),
                role=Role(claims["role"]),
                jti=claims["jti"],
                expires_at=datetime.fromtimestamp(claims["exp"], UTC),
            )
        except (KeyError, ValueError) as exc:
            raise AuthError() from exc


def new_refresh_token() -> tuple[str, str]:
    """Return ``(token, sha256_hex)``. 256 bits of entropy."""
    token = secrets.token_urlsafe(32)
    return token, hash_refresh_token(token)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
