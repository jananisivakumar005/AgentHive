"""Trace context crosses the MCP boundary: server spans share the caller's trace."""

from __future__ import annotations

import os
import uuid

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from agenthive.api.container import Container
from agenthive.domain.enums import AgentName, Role
from agenthive.mcp_client.gateway import MCPToolGateway
from agenthive.telemetry import span
from agenthive.tools.gateway import ToolCallContext
from tests.integration.helpers import INTEGRATION
from tests.mcp.test_mcp_servers import _execution

pytestmark = [
    *INTEGRATION,
    pytest.mark.skipif(
        not os.environ.get("TEST_BIZDATA_READER_URL"), reason="needs seeded bizdata"
    ),
]

EXPORTER = InMemorySpanExporter()


@pytest.fixture(scope="module", autouse=True)
def _provider() -> None:
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(EXPORTER))
    trace.set_tracer_provider(provider)


async def test_mcp_server_span_joins_caller_trace(
    gateway: MCPToolGateway, container: Container
) -> None:
    eid, uid = await _execution(container)
    ctx = ToolCallContext(
        execution_id=eid, user_id=uid, role=Role.ANALYST, agent=AgentName.DATABASE, subtask_id="t1"
    )
    EXPORTER.clear()
    with span("execution", execution_id=str(eid)) as root:
        out = await gateway.call(ctx, "list_tables", {})
        trace_id = root.get_span_context().trace_id
    assert out.ok
    spans = EXPORTER.get_finished_spans()
    server_side = [s for s in spans if s.name == "mcp.server.list_tables"]
    client_side = [s for s in spans if s.name == "mcp.tool_call"]
    assert server_side and client_side
    assert {s.context.trace_id for s in server_side + client_side} == {trace_id}
    assert uuid.UUID(int=0) != eid
