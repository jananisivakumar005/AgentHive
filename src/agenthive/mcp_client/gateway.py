"""MCP tool gateway: real MCP client-server calls over Streamable HTTP.

Per call:
1. client-side permission check (advisory; the server re-checks),
2. mint a short-lived token scoped to (execution, agent, server, allowed scopes),
3. open an MCP session with ``Authorization`` + W3C ``traceparent`` headers,
4. call the tool with a timeout; retry transient failures with backoff;
   a per-server circuit breaker stops hammering a dead server,
5. record the tool call and register successful output as evidence.

A connection per call keeps tokens per-call and makes server restarts/
disconnects harmless (no stale session state). The cost is a handshake per call,
which is small next to LLM latency.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any

import httpx2
from mcp.client.streamable_http import streamable_http_client

from agenthive.config import Settings
from agenthive.domain.enums import AgentName, EvidenceKind, ToolCallStatus
from agenthive.domain.errors import AppError, ErrorCode
from agenthive.execution.recorder import ExecutionRecorder
from agenthive.logging_config import get_logger
from agenthive.reliability import CircuitBreaker, backoff_delay
from agenthive.security.keys import load_private_key
from agenthive.security.mcp_tokens import MCPTokenIssuer
from agenthive.security.permissions import (
    AGENT_TOOLS,
    TOOL_REGISTRY,
    scopes_for,
    tool_allowed,
)
from agenthive.telemetry import inject_headers, span
from agenthive.tools.gateway import ToolCallContext, ToolOutcome, ToolSpec
from mcp import Client

log = get_logger(__name__)

EVIDENCE_KIND = {
    "execute_readonly_query": EvidenceKind.SQL_RESULT,
    "list_tables": EvidenceKind.SQL_RESULT,
    "describe_table": EvidenceKind.SQL_RESULT,
    "inspect_schema": EvidenceKind.SQL_RESULT,
    "read_csv": EvidenceKind.DATASET,
    "read_excel": EvidenceKind.DATASET,
    "retrieve_file_metadata": EvidenceKind.DATASET,
    "inspect_document": EvidenceKind.DATASET,
    "extract_pdf_text": EvidenceKind.DOCUMENT_TEXT,
    "calculate_statistics": EvidenceKind.STATISTIC,
    "detect_anomalies": EvidenceKind.STATISTIC,
    "analyse_trends": EvidenceKind.STATISTIC,
    "compare_periods": EvidenceKind.STATISTIC,
    "generate_chart": EvidenceKind.CHART,
    "search_web": EvidenceKind.SEARCH_RESULT,
    "retrieve_webpage": EvidenceKind.WEB_PAGE,
    "extract_page_content": EvidenceKind.WEB_PAGE,
}
UNTRUSTED_TOOLS = frozenset(
    {"extract_pdf_text", "search_web", "retrieve_webpage", "extract_page_content"}
)
NO_EVIDENCE = frozenset(
    {"create_notification", "request_human_approval", "retrieve_approval_status"}
)
RETRYABLE_CODES = frozenset({"TIMEOUT", "UNAVAILABLE", "RATE_LIMITED"})


@dataclass
class MCPToolGateway:
    settings: Settings
    recorder: ExecutionRecorder
    issuer: MCPTokenIssuer
    attempts: int = 3
    _specs: dict[str, ToolSpec] = field(default_factory=dict)
    _breakers: dict[str, CircuitBreaker] = field(default_factory=dict)

    @classmethod
    def from_settings(cls, settings: Settings, recorder: ExecutionRecorder) -> MCPToolGateway:
        issuer = MCPTokenIssuer(
            load_private_key(settings.mcp_token_private_key_path),
            issuer=settings.mcp_token_issuer,
            ttl_s=settings.mcp_token_ttl_seconds,
        )
        return cls(settings=settings, recorder=recorder, issuer=issuer)

    def url_for(self, server: str) -> str:
        return str(getattr(self.settings, f"mcp_{server}_url"))

    # ------------------------------------------------------------ discovery
    async def discover(self) -> dict[str, list[str]]:
        """Fetch typed tool schemas from every server (tools/list)."""
        found: dict[str, list[str]] = {}
        for server in sorted({s for s, _ in TOOL_REGISTRY.values()}):
            scopes = sorted({sc for t, (s, sc) in TOOL_REGISTRY.items() if s == server})
            token = self.issuer.issue(
                server=server,
                agent="discovery",
                execution_id=_NIL,
                user_id=_NIL,
                role="admin",
                scopes=scopes,
            )
            try:
                async with self._session(server, token) as client:
                    tools = (await client.list_tools()).tools
                for t in tools:
                    if t.name in TOOL_REGISTRY:
                        self._specs[t.name] = ToolSpec(
                            name=t.name,
                            server=server,
                            description=t.description or "",
                            input_schema=dict(t.input_schema),
                        )
                found[server] = [t.name for t in tools]
            except Exception as exc:
                log.warning("mcp.discovery_failed", server=server, error=type(exc).__name__)
        return found

    def tools_for(self, agent: AgentName) -> list[ToolSpec]:
        out = []
        for name in sorted(AGENT_TOOLS.get(agent, frozenset())):
            spec = self._specs.get(name)
            out.append(
                spec
                or ToolSpec(
                    name=name,
                    server=TOOL_REGISTRY[name][0],
                    description="(schema unavailable: server unreachable)",
                    input_schema={"properties": {}, "required": []},
                )
            )
        return out

    # ----------------------------------------------------------------- call
    def _session(self, server: str, token: str) -> Client:
        headers = inject_headers({"Authorization": f"Bearer {token}"})
        http = httpx2.AsyncClient(
            headers=headers, timeout=httpx2.Timeout(self.settings.mcp_call_timeout_s)
        )
        return Client(
            streamable_http_client(self.url_for(server), http_client=http),
            read_timeout_seconds=self.settings.mcp_call_timeout_s,
        )

    def _breaker(self, server: str) -> CircuitBreaker:
        return self._breakers.setdefault(
            server, CircuitBreaker(name=f"mcp:{server}", failure_threshold=5, reset_after_s=20)
        )

    async def call(self, ctx: ToolCallContext, tool: str, args: dict[str, Any]) -> ToolOutcome:
        if not tool_allowed(ctx.agent, tool):
            return ToolOutcome(
                ok=False,
                tool=tool,
                error_code="FORBIDDEN",
                error_message="tool not permitted for this agent",
            )
        server, scope = TOOL_REGISTRY[tool]
        scopes = [
            s
            for s in scopes_for(ctx.agent, ctx.role)
            if any(TOOL_REGISTRY[t] == (server, s) for t in TOOL_REGISTRY)
        ]
        if scope not in scopes:
            return ToolOutcome(
                ok=False,
                tool=tool,
                error_code="FORBIDDEN",
                error_message="your role does not permit this tool",
            )
        idem = hashlib.sha256(
            json.dumps(
                [str(ctx.execution_id), ctx.subtask_id, ctx.attempt, tool, args],
                sort_keys=True,
                default=str,
            ).encode()
        ).hexdigest()[:40]
        start = time.perf_counter()
        with span(
            "mcp.tool_call",
            server=server,
            tool=tool,
            agent=ctx.agent.value,
            execution_id=str(ctx.execution_id),
        ) as sp:
            outcome = await self._call_with_retry(ctx, server, tool, args, scopes)
            sp.set_attribute("ok", outcome.ok)
        outcome.latency_ms = int((time.perf_counter() - start) * 1000)
        status = (
            ToolCallStatus.SUCCEEDED
            if outcome.ok
            else (
                ToolCallStatus.TIMEOUT
                if outcome.error_code == "TIMEOUT"
                else ToolCallStatus.REJECTED
                if outcome.error_code in ("FORBIDDEN", "SQL_REJECTED", "VALIDATION")
                else ToolCallStatus.FAILED
            )
        )
        tc_id = await self.recorder.record_tool(
            ctx.execution_id,
            ctx.agent_run_id,
            server=server,
            tool=tool,
            args=args,
            status=status,
            error_code=outcome.error_code,
            latency_ms=outcome.latency_ms,
            idempotency_key=idem,
        )
        if outcome.ok and tool not in NO_EVIDENCE:
            outcome.evidence = await self.recorder.save_evidence(
                ctx.execution_id,
                tc_id,
                kind=EVIDENCE_KIND.get(tool, EvidenceKind.STATISTIC),
                tool=tool,
                source_ref=_source_ref(server, tool, args, outcome.data),
                payload={"_args": args, "result": outcome.data},
                untrusted=tool in UNTRUSTED_TOOLS,
            )
        return outcome

    async def _call_with_retry(
        self, ctx: ToolCallContext, server: str, tool: str, args: dict[str, Any], scopes: list[str]
    ) -> ToolOutcome:
        breaker = self._breaker(server)
        last = ToolOutcome(
            ok=False,
            tool=tool,
            error_code="UNAVAILABLE",
            error_message="not attempted",
            retryable=True,
        )
        for attempt in range(self.attempts):
            if not breaker.allow():
                return ToolOutcome(
                    ok=False,
                    tool=tool,
                    error_code="UNAVAILABLE",
                    error_message=f"{server} server circuit open",
                    retryable=True,
                )
            token = self.issuer.issue(
                server=server,
                agent=ctx.agent.value,
                execution_id=ctx.execution_id,
                user_id=ctx.user_id,
                role=ctx.role.value,
                scopes=scopes,
                approval_id=ctx.approval_id,
            )
            last = await self._once(server, token, tool, args)
            if last.ok or not last.retryable:
                breaker.record_success()
                return last
            breaker.record_failure()
            if attempt < self.attempts - 1:
                await asyncio.sleep(backoff_delay(attempt, base=0.3, cap=3))
        return last

    async def _once(self, server: str, token: str, tool: str, args: dict[str, Any]) -> ToolOutcome:
        try:
            async with asyncio.timeout(self.settings.mcp_call_timeout_s + 5):
                async with self._session(server, token) as client:
                    result = await client.call_tool(tool, args)
        except TimeoutError:
            return ToolOutcome(
                ok=False,
                tool=tool,
                error_code="TIMEOUT",
                error_message=f"{server} did not answer in time",
                retryable=True,
            )
        except Exception as exc:
            text = _flatten_exc(exc)
            if "401" in text or "Unauthorized" in text:
                return ToolOutcome(
                    ok=False,
                    tool=tool,
                    error_code="UNAUTHENTICATED",
                    error_message="server rejected the token",
                )
            log.warning("mcp.transport_error", server=server, tool=tool, error=type(exc).__name__)
            return ToolOutcome(
                ok=False,
                tool=tool,
                error_code="UNAVAILABLE",
                error_message=f"{server} unreachable",
                retryable=True,
            )
        if result.is_error:  # schema validation failed before our tool ran
            msg = " ".join(getattr(c, "text", "") for c in result.content)[:500]
            return ToolOutcome(ok=False, tool=tool, error_code="VALIDATION", error_message=msg)
        env = result.structured_content or {}
        if env.get("ok"):
            return ToolOutcome(ok=True, tool=tool, data=env.get("data"), meta=env.get("meta") or {})
        err = env.get("error") or {}
        code = str(err.get("code", "INTERNAL"))
        return ToolOutcome(
            ok=False,
            tool=tool,
            error_code=code,
            error_message=str(err.get("message", ""))[:800],
            retryable=bool(err.get("retryable")) or code in RETRYABLE_CODES,
        )


_NIL = __import__("uuid").UUID(int=0)


def _flatten_exc(exc: BaseException) -> str:
    parts = [f"{type(exc).__name__}: {exc}"]
    for sub in getattr(exc, "exceptions", []) or []:
        parts.append(_flatten_exc(sub))
    if exc.__cause__ is not None:
        parts.append(_flatten_exc(exc.__cause__))
    return " | ".join(parts)


def _source_ref(server: str, tool: str, args: dict[str, Any], data: Any) -> str:
    if tool == "execute_readonly_query":
        return (
            f"SQL on {', '.join((data or {}).get('tables', [])) or 'business DB'}: "
            f"{str(args.get('sql', ''))[:300]}"
        )
    if tool in ("retrieve_webpage", "extract_page_content"):
        return str((data or {}).get("url") or args.get("url"))
    if tool == "search_web":
        return f"web search ({(data or {}).get('provider')}): {args.get('query')}"
    if "dataset" in args or "file_id" in args:
        return f"{tool} on {args.get('dataset') or args.get('file_id')}"
    return f"{server}.{tool}"


def raise_if_unavailable(outcome: ToolOutcome) -> None:  # pragma: no cover - helper for callers
    if not outcome.ok and outcome.error_code == "UNAVAILABLE":
        raise AppError(ErrorCode.UNAVAILABLE, outcome.error_message or "tool unavailable")
