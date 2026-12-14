"""Composition root for the worker: builds the runtime services from settings."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agenthive.config import Settings
from agenthive.execution.recorder import ExecutionRecorder
from agenthive.guardrails.output import OutputGuard
from agenthive.logging_config import get_logger
from agenthive.mcp_client.gateway import MCPToolGateway
from agenthive.memory.service import MemoryService
from agenthive.routing.service import RoutingService

log = get_logger(__name__)


@dataclass
class RuntimeServices:
    tools: MCPToolGateway
    memory: MemoryService
    routing: RoutingService
    output_guard: OutputGuard


async def build_runtime_services(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession], redis: Redis, **_: Any
) -> RuntimeServices:
    tools = MCPToolGateway.from_settings(settings, ExecutionRecorder(sessionmaker))
    found = await tools.discover()
    log.info("mcp.discovered", servers={k: len(v) for k, v in found.items()})
    memory = MemoryService.from_settings(settings, sessionmaker)
    routing = RoutingService.from_settings(settings, sessionmaker)
    return RuntimeServices(tools=tools, memory=memory, routing=routing, output_guard=OutputGuard())
