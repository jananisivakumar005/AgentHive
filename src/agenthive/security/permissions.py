"""Static agent → tool permission matrix (blueprint §9.4).

This is code, not data: no LLM output, routing policy or runtime setting can
change it. MCP servers enforce the *scopes* derived from it independently
(defence in depth: the client-side allowlist is advisory, the server check is
authoritative).
"""

from __future__ import annotations

from types import MappingProxyType

from agenthive.domain.enums import AgentName, Role

# tool name -> (server, scope)
TOOL_REGISTRY: MappingProxyType[str, tuple[str, str]] = MappingProxyType(
    {
        "list_tables": ("database", "db.schema"),
        "describe_table": ("database", "db.schema"),
        "inspect_schema": ("database", "db.schema"),
        "execute_readonly_query": ("database", "db.query"),
        "retrieve_file_metadata": ("files", "file.read"),
        "read_csv": ("files", "file.read"),
        "read_excel": ("files", "file.read"),
        "extract_pdf_text": ("files", "file.read"),
        "inspect_document": ("files", "file.read"),
        "calculate_statistics": ("analytics", "analytics.calc"),
        "detect_anomalies": ("analytics", "analytics.calc"),
        "analyse_trends": ("analytics", "analytics.calc"),
        "compare_periods": ("analytics", "analytics.calc"),
        "generate_chart": ("analytics", "analytics.chart"),
        "search_web": ("research", "research.search"),
        "retrieve_webpage": ("research", "research.fetch"),
        "extract_page_content": ("research", "research.fetch"),
        "create_notification": ("notify", "notify.send"),
        "request_human_approval": ("notify", "approval.request"),
        "retrieve_approval_status": ("notify", "approval.request"),
    }
)

AGENT_TOOLS: MappingProxyType[AgentName, frozenset[str]] = MappingProxyType(
    {
        AgentName.SUPERVISOR: frozenset(),
        AgentName.RESEARCH: frozenset({"search_web", "retrieve_webpage", "extract_page_content"}),
        AgentName.DATA_ANALYST: frozenset(
            {
                "retrieve_file_metadata",
                "read_csv",
                "read_excel",
                "extract_pdf_text",
                "inspect_document",
                "calculate_statistics",
                "detect_anomalies",
                "analyse_trends",
                "compare_periods",
                "generate_chart",
            }
        ),
        AgentName.DATABASE: frozenset(
            {"list_tables", "describe_table", "inspect_schema", "execute_readonly_query"}
        ),
        AgentName.CRITIC: frozenset({"calculate_statistics"}),
        AgentName.REPORT: frozenset(
            {
                "generate_chart",
                "create_notification",
                "request_human_approval",
                "retrieve_approval_status",
            }
        ),
    }
)

# Scopes a user role may never delegate to an agent.
ROLE_DENIED_SCOPES: MappingProxyType[Role, frozenset[str]] = MappingProxyType(
    {
        Role.VIEWER: frozenset({"db.query", "file.read", "notify.send"}),
        Role.ANALYST: frozenset(),
        Role.ADMIN: frozenset(),
    }
)

# Tools whose side effects leave the platform: always gated by human approval.
APPROVAL_REQUIRED_TOOLS: frozenset[str] = frozenset({"create_notification"})


def tool_allowed(agent: AgentName, tool: str) -> bool:
    return tool in AGENT_TOOLS.get(agent, frozenset()) and tool in TOOL_REGISTRY


def scopes_for(agent: AgentName, role: Role) -> list[str]:
    scopes = {TOOL_REGISTRY[t][1] for t in AGENT_TOOLS.get(agent, frozenset())}
    return sorted(scopes - ROLE_DENIED_SCOPES[role])


def required_scope(tool: str) -> str:
    return TOOL_REGISTRY[tool][1]
