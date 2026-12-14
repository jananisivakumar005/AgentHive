"""Shared MCP server plumbing: bearer-token verification, scope checks, envelopes,
rate limits, logging, health route, and the uvicorn entrypoint.

Authorization is enforced HERE, in each server, using only the public key:
the worker's client-side allowlist is advisory (blueprint §9.2).
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

import jwt
import uvicorn
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel
from redis.asyncio import Redis
from starlette.requests import Request
from starlette.responses import JSONResponse

from agenthive.config import Settings
from agenthive.domain.errors import AppError, ErrorCode
from agenthive.logging_config import configure_logging, get_logger
from agenthive.security.keys import load_public_key
from agenthive.security.mcp_tokens import MCPClaims, audience_for, verify_mcp_token
from agenthive.security.ratelimit import RateLimiter

log = get_logger("agenthive.mcp")

PORTS = {"database": 8101, "files": 8102, "analytics": 8103, "research": 8104, "notify": 8105}


class ToolError(BaseModel):
    code: str
    message: str
    retryable: bool = False


class Envelope(BaseModel):
    """Uniform structured response for every tool."""

    ok: bool
    data: Any = None
    error: ToolError | None = None
    meta: dict[str, Any] = {}


class JWTVerifier:
    """MCP SDK TokenVerifier: EdDSA signature, audience, issuer, expiry."""

    def __init__(self, settings: Settings, server: str) -> None:
        self._key = load_public_key(settings.mcp_token_public_key_path)
        self._server = server
        self._issuer = settings.mcp_token_issuer

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            claims = verify_mcp_token(token, self._key, server=self._server, issuer=self._issuer)
        except jwt.PyJWTError as exc:
            log.warning("mcp.auth_rejected", server=self._server, reason=type(exc).__name__)
            return None
        return AccessToken(
            token=token,
            client_id=f"agent:{claims.agent}",
            scopes=sorted(claims.scopes),
            expires_at=int(claims.raw["exp"]),
            subject=claims.user_id,
            claims=claims.raw,
        )


def current_claims() -> MCPClaims:
    tok = get_access_token()
    if tok is None or tok.claims is None:
        raise AppError(ErrorCode.UNAUTHENTICATED, "no token")
    raw = tok.claims
    return MCPClaims(
        agent=tok.client_id.removeprefix("agent:"),
        execution_id=str(raw["exec"]),
        user_id=str(raw["uid"]),
        role=str(raw.get("role", "")),
        scopes=frozenset(tok.scopes),
        approval_id=raw.get("apr"),
        raw=raw,
    )


@dataclass
class ToolRuntime:
    server: str
    settings: Settings
    limiter: RateLimiter | None

    async def run(
        self, tool: str, scope: str, fn: Callable[[MCPClaims], Awaitable[Any]]
    ) -> Envelope:
        """Authorize, rate-limit, execute, and wrap in an Envelope. Never raises."""
        from agenthive.telemetry import span

        with span(f"mcp.server.{tool}", server=self.server) as sp:
            env = await self._run(tool, scope, fn)
            sp.set_attribute("ok", env.ok)
            if env.error:
                sp.set_attribute("error.code", env.error.code)
        return env

    async def _run(
        self, tool: str, scope: str, fn: Callable[[MCPClaims], Awaitable[Any]]
    ) -> Envelope:
        start = time.perf_counter()
        claims: MCPClaims | None = None
        try:
            claims = current_claims()
            if scope not in claims.scopes:
                raise AppError(ErrorCode.FORBIDDEN, f"scope '{scope}' required for {tool}")
            if self.limiter is not None:
                await self.limiter.enforce(
                    f"mcp:{self.server}:{tool}:{claims.user_id}",
                    limit=self.settings.mcp_tool_rate_limit,
                    window_seconds=60,
                    fail_closed=False,
                )
            data = await fn(claims)
            env = Envelope(ok=True, data=data)
        except AppError as exc:
            env = Envelope(
                ok=False,
                error=ToolError(
                    code=exc.code.value, message=exc.detail[:800], retryable=exc.retryable
                ),
            )
        except ToolInputError as exc:
            env = Envelope(ok=False, error=ToolError(code=exc.code, message=str(exc)[:800]))
        except Exception as exc:
            log.exception("mcp.tool_crashed", server=self.server, tool=tool)
            env = Envelope(
                ok=False, error=ToolError(code="INTERNAL", message=f"{type(exc).__name__}")
            )
        ms = int((time.perf_counter() - start) * 1000)
        env.meta["duration_ms"] = ms
        log.info(
            "mcp.tool_call",
            server=self.server,
            tool=tool,
            ok=env.ok,
            error=env.error.code if env.error else None,
            duration_ms=ms,
            agent=claims.agent if claims else None,
            execution_id=claims.execution_id if claims else None,
        )
        return env


class ToolInputError(ValueError):
    def __init__(self, message: str, code: str = "VALIDATION") -> None:
        super().__init__(message)
        self.code = code


def build_server(name: str, settings: Settings, instructions: str) -> MCPServer:
    port = PORTS[name]
    server = MCPServer(
        f"agenthive-{name}",
        instructions=instructions,
        version="1.0.0",
        token_verifier=JWTVerifier(settings, name),
        auth=AuthSettings(
            issuer_url="https://agenthive.local/issuer",
            resource_server_url=f"http://mcp-{name}:{port}/mcp",
            required_scopes=None,
            # Our verifier already enforces aud = mcp-<server>.
            validate_token_resource=False,
        ),
    )

    @server.custom_route("/healthz", methods=["GET"])  # type: ignore[untyped-decorator]
    async def healthz(_: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "server": name, "audience": audience_for(name)})

    return server


def runtime(name: str, settings: Settings) -> ToolRuntime:
    redis = Redis.from_url(settings.redis_url.get_secret_value(), socket_timeout=2.0)
    return ToolRuntime(server=name, settings=settings, limiter=RateLimiter(redis))


def asgi_app(server: MCPServer, settings: Settings) -> Any:
    from agenthive.telemetry import TraceContextMiddleware

    return TraceContextMiddleware(
        server.streamable_http_app(
            stateless_http=True,
            json_response=True,
            transport_security=TransportSecuritySettings(
                enable_dns_rebinding_protection=True,
                allowed_hosts=settings.mcp_allowed_hosts,
                allowed_origins=[],
            ),
        ),
        name=f"mcp-{server.name}",
    )


def serve(
    name: str,
    factory: Callable[[Settings], MCPServer],
    settings: Settings,
    host: Literal["0.0.0.0", "127.0.0.1"] = "0.0.0.0",  # noqa: S104 - container must listen on all interfaces # nosec B104 - container listens on all interfaces
) -> None:
    configure_logging(settings.log_level, json=settings.log_json)
    from agenthive.telemetry import setup_telemetry

    setup_telemetry(settings, f"agenthive-mcp-{name}")
    uvicorn.run(
        asgi_app(factory(settings), settings), host=host, port=PORTS[name], log_level="warning"
    )
