"""Short-lived agent→MCP tokens (blueprint §9.2).

The worker signs (private key); each MCP server verifies with the public key
only. Claims bind the token to one execution, one agent, one server audience
and the scopes the static permission matrix allows for that agent and user role.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

ALGORITHM = "EdDSA"


def audience_for(server: str) -> str:
    return f"mcp-{server}"


@dataclass(frozen=True, slots=True)
class MCPClaims:
    agent: str
    execution_id: str
    user_id: str
    role: str
    scopes: frozenset[str]
    approval_id: str | None
    raw: dict[str, Any]


class MCPTokenIssuer:
    def __init__(self, private_key: Ed25519PrivateKey, *, issuer: str, ttl_s: int) -> None:
        self._key = private_key
        self._issuer = issuer
        self._ttl = timedelta(seconds=ttl_s)

    def issue(
        self,
        *,
        server: str,
        agent: str,
        execution_id: uuid.UUID,
        user_id: uuid.UUID,
        role: str,
        scopes: list[str],
        approval_id: str | None = None,
    ) -> str:
        now = datetime.now(UTC)
        claims: dict[str, Any] = {
            "iss": self._issuer,
            "aud": audience_for(server),
            "sub": f"agent:{agent}",
            "exec": str(execution_id),
            "uid": str(user_id),
            "role": role,
            "scope": " ".join(sorted(scopes)),
            "iat": int(now.timestamp()),
            "nbf": int(now.timestamp()),
            "exp": int((now + self._ttl).timestamp()),
            "jti": uuid.uuid4().hex,
        }
        if approval_id:
            claims["apr"] = approval_id
        return jwt.encode(claims, self._key, algorithm=ALGORITHM)


def verify_mcp_token(
    token: str, public_key: Ed25519PublicKey, *, server: str, issuer: str
) -> MCPClaims:
    """Raises ``jwt.PyJWTError`` on any problem."""
    claims = jwt.decode(
        token,
        public_key,
        algorithms=[ALGORITHM],
        audience=audience_for(server),
        issuer=issuer,
        leeway=5,
        options={"require": ["exp", "iat", "sub", "aud", "iss", "exec", "uid"]},
    )
    sub = str(claims["sub"])
    if not sub.startswith("agent:"):
        raise jwt.InvalidTokenError("subject is not an agent")
    return MCPClaims(
        agent=sub.removeprefix("agent:"),
        execution_id=str(claims["exec"]),
        user_id=str(claims["uid"]),
        role=str(claims.get("role", "")),
        scopes=frozenset(str(claims.get("scope", "")).split()),
        approval_id=claims.get("apr"),
        raw=claims,
    )
