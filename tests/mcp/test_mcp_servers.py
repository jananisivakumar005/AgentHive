"""MCP protocol tests: real client <-> server over HTTP, server-side authorization."""

from __future__ import annotations

import hashlib
import os
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest
import sqlalchemy as sa
from mcp.client.streamable_http import streamable_http_client

from agenthive.api.container import Container
from agenthive.config import Settings
from agenthive.db.models import Approval, Execution, Notification, ToolCall, User
from agenthive.domain.enums import AgentName, ApprovalStatus, Role
from agenthive.mcp_client.gateway import MCPToolGateway
from agenthive.security.keys import generate_pair, load_private_key
from agenthive.security.mcp_tokens import MCPTokenIssuer
from agenthive.security.passwords import hash_password
from agenthive.services.files import store_upload
from agenthive.tools.gateway import ToolCallContext
from mcp import Client
from tests.integration.helpers import INTEGRATION

pytestmark = [
    *INTEGRATION,
    pytest.mark.skipif(
        not os.environ.get("TEST_BIZDATA_READER_URL"), reason="needs seeded bizdata"
    ),
]


async def _execution(
    container: Container, role: Role = Role.ANALYST, email: str = "mcp@x.io"
) -> tuple[uuid.UUID, uuid.UUID]:
    async with container.sessionmaker() as s:
        user = await s.scalar(sa.select(User).where(User.email == email))
        if user is None:
            user = User(email=email, password_hash=hash_password("x"), role=role)
            s.add(user)
            await s.flush()
        exe = Execution(user_id=user.id, objective="test objective")
        s.add(exe)
        await s.commit()
        return exe.id, user.id


def _ctx(
    eid: uuid.UUID,
    uid: uuid.UUID,
    agent: AgentName,
    role: Role = Role.ANALYST,
    approval_id: str | None = None,
) -> ToolCallContext:
    return ToolCallContext(
        execution_id=eid,
        user_id=uid,
        role=role,
        agent=agent,
        subtask_id="t1",
        approval_id=approval_id,
    )


async def raw_call(
    settings: Settings, server: str, token: str, tool: str, args: dict[str, Any]
) -> Any:
    http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    async with Client(
        streamable_http_client(getattr(settings, f"mcp_{server}_url"), http_client=http)
    ) as c:
        return await c.call_tool(tool, args)


# ----------------------------------------------------------------- discovery


async def test_discovery_returns_typed_schemas(gateway: MCPToolGateway) -> None:
    specs = {s.name: s for s in gateway.tools_for(AgentName.DATABASE)}
    assert set(specs) == {
        "list_tables",
        "describe_table",
        "inspect_schema",
        "execute_readonly_query",
    }
    schema = specs["execute_readonly_query"].input_schema
    assert "sql" in schema["required"] and schema["properties"]["max_rows"]["maximum"] == 10000


# ------------------------------------------------------------------ database


async def test_database_query_and_evidence(gateway: MCPToolGateway, container: Container) -> None:
    eid, uid = await _execution(container)
    out = await gateway.call(
        _ctx(eid, uid, AgentName.DATABASE),
        "execute_readonly_query",
        {
            "sql": "SELECT r.name, count(*) AS orders FROM sales.orders o "
            "JOIN sales.regions r USING (region_id) GROUP BY 1 "
            "ORDER BY 1"
        },
    )
    assert out.ok, out.error_message
    assert out.data["row_count"] == 5 and out.data["tables"] == ["sales.orders", "sales.regions"]
    assert out.evidence is not None and out.evidence.kind.value == "sql_result"
    assert any(k.endswith(".orders") for k in out.evidence.numbers)
    tables = await gateway.call(_ctx(eid, uid, AgentName.DATABASE), "list_tables", {})
    names = {t["table"] for t in tables.data["tables"]}
    assert "sales.orders" in names and not any(n.startswith("restricted") for n in names)


@pytest.mark.parametrize(
    ("sql", "code"),
    [
        ("SELECT * FROM restricted.employee_salaries", "SQL_REJECTED"),
        ("DELETE FROM sales.orders", "SQL_REJECTED"),
        ("SELECT pg_sleep(30)", "SQL_REJECTED"),
        ("SELECT nonexistent FROM sales.orders", "SQL_ERROR"),
    ],
)
async def test_database_rejects_unsafe_sql(
    gateway: MCPToolGateway, container: Container, sql: str, code: str
) -> None:
    eid, uid = await _execution(container)
    out = await gateway.call(
        _ctx(eid, uid, AgentName.DATABASE), "execute_readonly_query", {"sql": sql}
    )
    assert not out.ok and out.error_code == code
    async with container.sessionmaker() as s:
        row = await s.scalar(sa.select(ToolCall).where(ToolCall.execution_id == eid))
    assert row is not None and row.status.value in ("rejected", "failed")


async def test_statement_timeout_enforced(
    gateway: MCPToolGateway, container: Container, mcp_settings: Settings
) -> None:
    eid, uid = await _execution(container)
    heavy = (
        "SELECT count(*) FROM sales.order_items a CROSS JOIN sales.order_items b "
        "CROSS JOIN sales.regions c"
    )
    out = await gateway.call(
        _ctx(eid, uid, AgentName.DATABASE), "execute_readonly_query", {"sql": heavy}
    )
    assert not out.ok and out.error_code == "TIMEOUT"


# --------------------------------------------------------- server-side authz


async def test_server_rejects_missing_scope_even_if_client_is_bypassed(
    gateway: MCPToolGateway, mcp_settings: Settings, container: Container
) -> None:
    eid, uid = await _execution(container)
    token = gateway.issuer.issue(
        server="database",
        agent="research",
        execution_id=eid,
        user_id=uid,
        role="analyst",
        scopes=["db.schema"],
    )
    res = await raw_call(
        mcp_settings,
        "database",
        token,
        "execute_readonly_query",
        {"sql": "SELECT 1 FROM sales.regions"},
    )
    assert res.structured_content["ok"] is False
    assert res.structured_content["error"]["code"] == "FORBIDDEN"


async def test_server_rejects_wrong_audience_forged_and_expired_tokens(
    gateway: MCPToolGateway, mcp_settings: Settings, container: Container, tmp_path: Any
) -> None:
    eid, uid = await _execution(container)
    wrong_aud = gateway.issuer.issue(
        server="files",
        agent="database",
        execution_id=eid,
        user_id=uid,
        role="analyst",
        scopes=["db.query"],
    )
    generate_pair(tmp_path, "evil")
    forged = MCPTokenIssuer(
        load_private_key(tmp_path / "evil_private.pem"),
        issuer=mcp_settings.mcp_token_issuer,
        ttl_s=60,
    ).issue(
        server="database",
        agent="database",
        execution_id=eid,
        user_id=uid,
        role="admin",
        scopes=["db.query"],
    )
    expired = MCPTokenIssuer(
        load_private_key(mcp_settings.mcp_token_private_key_path),
        issuer=mcp_settings.mcp_token_issuer,
        ttl_s=30,
    )
    expired._ttl = timedelta(seconds=-60)
    old = expired.issue(
        server="database",
        agent="database",
        execution_id=eid,
        user_id=uid,
        role="analyst",
        scopes=["db.query"],
    )
    for token in (wrong_aud, forged, old, "garbage"):
        with pytest.raises(BaseException) as exc:  # transport surfaces HTTP 401
            await raw_call(mcp_settings, "database", token, "list_tables", {})
        assert (
            "401" in repr(exc.value)
            or "Unauthorized" in repr(exc.value)
            or exc.value.__class__.__name__
            in ("ExceptionGroup", "BaseExceptionGroup", "HTTPStatusError", "McpError", "MCPError")
        )


async def test_client_refuses_tool_outside_agent_allowlist(
    gateway: MCPToolGateway, container: Container
) -> None:
    eid, uid = await _execution(container)
    out = await gateway.call(
        _ctx(eid, uid, AgentName.RESEARCH),
        "execute_readonly_query",
        {"sql": "SELECT 1 FROM sales.regions"},
    )
    assert not out.ok and out.error_code == "FORBIDDEN"


async def test_schema_validation_errors_are_structured(
    gateway: MCPToolGateway, container: Container
) -> None:
    eid, uid = await _execution(container)
    out = await gateway.call(
        _ctx(eid, uid, AgentName.DATABASE),
        "describe_table",
        {"table": "sales.orders; DROP TABLE x"},
    )
    assert not out.ok and out.error_code == "VALIDATION"


# --------------------------------------------------------- files + analytics


CSV = (
    b"date,region,revenue,units\n"
    + b"\n".join(
        f"2025-{m:02d}-01,{r},{(1000 + m * 10) * (0.5 if r == 'North' and m >= 7 else 1):.0f},"
        f"{m}".encode()
        for m in range(1, 13)
        for r in ("North", "South")
    )
    + b"\n2025-12-15,South,99999,1\n"
)


async def test_files_and_analytics_pipeline(
    gateway: MCPToolGateway, container: Container, mcp_settings: Settings
) -> None:
    eid, uid = await _execution(container)
    async with container.sessionmaker() as s:
        f = await store_upload(
            s,
            user_id=uid,
            filename="sales.csv",
            data=CSV,
            root=mcp_settings.storage_root,
            max_bytes=10_000_000,
        )
    ctx = _ctx(eid, uid, AgentName.DATA_ANALYST)
    read = await gateway.call(ctx, "read_csv", {"file_id": str(f.id), "preview_rows": 3})
    assert read.ok and read.data["row_count"] == 25 and len(read.data["preview"]) == 3
    handle = read.data["dataset_handle"]
    st = await gateway.call(
        ctx,
        "calculate_statistics",
        {"dataset": handle, "columns": ["revenue"], "group_by": "region"},
    )
    assert st.ok and st.data["groups"]["North"]["revenue"]["count"] == 12
    cmp_ = await gateway.call(
        ctx,
        "compare_periods",
        {
            "dataset": handle,
            "date_column": "date",
            "value_column": "revenue",
            "period_a_start": "2025-01-01",
            "period_a_end": "2025-06-30",
            "period_b_start": "2025-07-01",
            "period_b_end": "2025-12-31",
            "segment_by": "region",
        },
    )
    assert cmp_.ok and cmp_.data["largest_decline"]["segment"] == "North"
    an = await gateway.call(ctx, "detect_anomalies", {"dataset": handle, "column": "revenue"})
    assert an.ok and any(a["value"] == 99999 for a in an.data["anomalies"])
    tr = await gateway.call(
        ctx,
        "analyse_trends",
        {"dataset": handle, "date_column": "date", "value_column": "revenue", "freq": "Q"},
    )
    assert tr.ok and tr.data["periods"] == 4
    ch = await gateway.call(
        ctx,
        "generate_chart",
        {"dataset": handle, "kind": "line", "x": "date", "y": "revenue", "freq": "M"},
    )
    assert ch.ok and ch.data["artifact_id"].endswith(".png")


async def test_other_users_file_is_invisible(
    gateway: MCPToolGateway, container: Container, mcp_settings: Settings
) -> None:
    _eid, uid = await _execution(container, email="owner@x.io")
    async with container.sessionmaker() as s:
        f = await store_upload(
            s,
            user_id=uid,
            filename="s.csv",
            data=CSV,
            root=mcp_settings.storage_root,
            max_bytes=10_000_000,
        )
    other_eid, other_uid = await _execution(container, email="thief@x.io")
    out = await gateway.call(
        _ctx(other_eid, other_uid, AgentName.DATA_ANALYST), "read_csv", {"file_id": str(f.id)}
    )
    assert not out.ok and out.error_code == "NOT_FOUND"


# ------------------------------------------------------------------ research


async def test_research_fixture_search_and_untrusted_marking(
    gateway: MCPToolGateway, container: Container
) -> None:
    eid, uid = await _execution(container)
    ctx = _ctx(eid, uid, AgentName.RESEARCH)
    res = await gateway.call(ctx, "search_web", {"query": "electronics distributor north 2025"})
    assert res.ok and res.data["provider"] == "fixture" and res.data["results"]
    url = res.data["results"][0]["url"]
    page = await gateway.call(ctx, "extract_page_content", {"url": url})
    assert page.ok and "fictional fixture" in page.data["content"]
    assert page.evidence is not None and page.evidence.untrusted
    assert "<untrusted_data>" in page.for_llm()


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest/meta-data/",
        "https://localhost/admin",
        "https://127.0.0.1/",
        "https://10.0.0.5/internal",
        "file:///etc/passwd",
        "https://user:pw@retail-insights.example/x",
        "https://[::ffff:127.0.0.1]/",
    ],
)
async def test_ssrf_blocked(gateway: MCPToolGateway, container: Container, url: str) -> None:
    eid, uid = await _execution(container)
    out = await gateway.call(_ctx(eid, uid, AgentName.RESEARCH), "retrieve_webpage", {"url": url})
    assert not out.ok and out.error_code == "FORBIDDEN"


# -------------------------------------------------------------------- notify


async def _approval(
    container: Container, eid: uuid.UUID, status: ApprovalStatus, digest: str
) -> uuid.UUID:
    async with container.sessionmaker() as s:
        a = Approval(
            execution_id=eid,
            action="deliver_report",
            justification="x",
            payload_digest=digest,
            status=status,
            idempotency_key=uuid.uuid4().hex,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )
        s.add(a)
        await s.commit()
        return a.id


async def test_external_notification_requires_matching_approval(
    gateway: MCPToolGateway, container: Container
) -> None:
    eid, uid = await _execution(container)
    digest = hashlib.sha256(b"payload").hexdigest()
    args = {
        "channel": "email",
        "recipient": "cfo@example.com",
        "subject": "Report",
        "body": "hello",
        "payload_digest": digest,
    }
    # no approval at all
    out = await gateway.call(
        _ctx(eid, uid, AgentName.REPORT),
        "create_notification",
        args | {"idempotency_key": "n-0001-aaaa"},
    )
    assert not out.ok and out.error_code == "FORBIDDEN"
    pending = await _approval(container, eid, ApprovalStatus.PENDING, digest)
    out = await gateway.call(
        _ctx(eid, uid, AgentName.REPORT, approval_id=str(pending)),
        "create_notification",
        args | {"approval_id": str(pending), "idempotency_key": "n-0002-aaaa"},
    )
    assert not out.ok and out.error_code == "FORBIDDEN"
    ok = await _approval(container, eid, ApprovalStatus.APPROVED, digest)
    swapped = args | {
        "payload_digest": hashlib.sha256(b"other").hexdigest(),
        "approval_id": str(ok),
        "idempotency_key": "n-0003-aaaa",
    }
    out = await gateway.call(
        _ctx(eid, uid, AgentName.REPORT, approval_id=str(ok)), "create_notification", swapped
    )
    assert not out.ok and out.error_code == "FORBIDDEN"
    good = args | {"approval_id": str(ok), "idempotency_key": "n-0004-aaaa"}
    first = await gateway.call(
        _ctx(eid, uid, AgentName.REPORT, approval_id=str(ok)), "create_notification", good
    )
    second = await gateway.call(
        _ctx(eid, uid, AgentName.REPORT, approval_id=str(ok)), "create_notification", good
    )
    assert first.ok and first.data["status"] == "outbox"  # no SMTP configured: never "sent"
    assert second.ok and second.data["duplicate"] is True
    async with container.sessionmaker() as s:
        assert await s.scalar(sa.select(sa.func.count()).select_from(Notification)) == 1


async def test_approval_from_other_execution_rejected(
    gateway: MCPToolGateway, container: Container
) -> None:
    eid, uid = await _execution(container)
    other, _ = await _execution(container)
    digest = hashlib.sha256(b"p").hexdigest()
    foreign = await _approval(container, other, ApprovalStatus.APPROVED, digest)
    out = await gateway.call(
        _ctx(eid, uid, AgentName.REPORT, approval_id=str(foreign)),
        "create_notification",
        {
            "channel": "email",
            "recipient": "a@b.io",
            "subject": "s",
            "body": "b",
            "approval_id": str(foreign),
            "payload_digest": digest,
            "idempotency_key": "n-0005-aaaa",
        },
    )
    assert not out.ok and out.error_code == "FORBIDDEN"


# ---------------------------------------------------------------- resilience


async def test_server_down_returns_unavailable_and_opens_breaker(
    mcp_settings: Settings, container: Container
) -> None:
    from agenthive.execution.recorder import ExecutionRecorder

    dead = mcp_settings.model_copy(
        update={"mcp_database_url": "http://127.0.0.1:1/mcp", "mcp_call_timeout_s": 2.0}
    )
    gw = MCPToolGateway.from_settings(dead, ExecutionRecorder(container.sessionmaker))
    gw.attempts = 2
    eid, uid = await _execution(container)
    for _ in range(3):
        out = await gw.call(_ctx(eid, uid, AgentName.DATABASE), "list_tables", {})
        assert not out.ok and out.error_code == "UNAVAILABLE" and out.retryable
    out = await gw.call(_ctx(eid, uid, AgentName.DATABASE), "list_tables", {})
    assert "circuit open" in (out.error_message or "")
