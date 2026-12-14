"""Start all five MCP servers on localhost (real Streamable HTTP) for protocol tests."""

from __future__ import annotations

import asyncio
import os
import socket
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from pydantic import SecretStr

from agenthive.api.container import Container
from agenthive.config import Settings
from agenthive.execution.recorder import ExecutionRecorder
from agenthive.mcp_client.gateway import MCPToolGateway
from agenthive.mcp_servers import analytics, common, database, files, notify, research

ROOT = Path(__file__).resolve().parents[1]
SERVERS = {
    "database": database,
    "files": files,
    "analytics": analytics,
    "research": research,
    "notify": notify,
}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="session")
def mcp_ports() -> dict[str, int]:
    return {name: _free_port() for name in SERVERS}


@pytest.fixture(scope="session")
def mcp_settings(settings: Settings, mcp_ports: dict[str, int]) -> Settings:
    reader = os.environ.get("TEST_BIZDATA_READER_URL")
    update: dict[str, Any] = {
        f"mcp_{n}_url": f"http://127.0.0.1:{p}/mcp" for n, p in mcp_ports.items()
    }
    update |= {
        "bizdata_url": SecretStr(reader) if reader else None,
        "mcp_app_db_url": settings.database_url,
        "search_provider": "fixture",
        "search_fixture_path": ROOT / "eval" / "fixtures" / "search",
        "notification_outbox": settings.artifact_root / "outbox",
        "mcp_call_timeout_s": 10.0,
    }
    return settings.model_copy(update=update)


@pytest.fixture(scope="session")
async def mcp_servers(
    mcp_settings: Settings, mcp_ports: dict[str, int], container: Container
) -> AsyncIterator[dict[str, uvicorn.Server]]:
    running: dict[str, uvicorn.Server] = {}
    tasks = []
    for name, module in SERVERS.items():
        app = common.asgi_app(module.create_server(mcp_settings), mcp_settings)
        srv = uvicorn.Server(
            uvicorn.Config(
                app, host="127.0.0.1", port=mcp_ports[name], log_level="warning", lifespan="on"
            )
        )
        running[name] = srv
        tasks.append(asyncio.create_task(srv.serve()))
    for _ in range(100):
        if all(s.started for s in running.values()):
            break
        await asyncio.sleep(0.05)
    yield running
    for s in running.values():
        s.should_exit = True
    await asyncio.gather(*tasks, return_exceptions=True)


@pytest.fixture
async def gateway(
    mcp_settings: Settings, container: Container, mcp_servers: dict[str, uvicorn.Server]
) -> MCPToolGateway:
    gw = MCPToolGateway.from_settings(mcp_settings, ExecutionRecorder(container.sessionmaker))
    await gw.discover()
    return gw
