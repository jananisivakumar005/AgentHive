"""Application configuration.

All configuration comes from environment variables (or a local ``.env`` file).
Nothing secret is hardcoded; secrets are typed as ``SecretStr`` so they are
never printed by accident (``repr`` shows ``**********``).
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppEnv(StrEnum):
    LOCAL = "local"
    CI = "ci"
    PROD = "prod"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: AppEnv = AppEnv.LOCAL
    app_name: str = "AgentHive"
    log_level: str = "INFO"
    log_json: bool = True
    enable_docs: bool = True

    # --- Databases -------------------------------------------------------
    database_url: SecretStr = SecretStr(
        "postgresql+asyncpg://agenthive_app:agenthive_app@localhost:5432/agenthive"
    )
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=5, ge=0, le=100)
    db_statement_timeout_ms: int = Field(default=15_000, ge=100)

    # Privileged connection used ONLY by the seed command to create the
    # business schema. Never given to the API, worker or MCP servers.
    bizdata_admin_url: SecretStr | None = None
    # Read-only business DB connection (used by the Database MCP server, Phase 4).
    bizdata_url: SecretStr | None = None

    # --- Redis -----------------------------------------------------------
    redis_url: SecretStr = SecretStr("redis://localhost:6379/0")

    # --- Auth ------------------------------------------------------------
    jwt_private_key_path: Path = Path("secrets/jwt_private.pem")
    jwt_public_key_path: Path = Path("secrets/jwt_public.pem")
    jwt_issuer: str = "agenthive"
    jwt_audience: str = "agenthive-api"
    access_token_ttl_seconds: int = Field(default=900, ge=60, le=3600)
    refresh_token_ttl_seconds: int = Field(default=7 * 24 * 3600, ge=3600)
    refresh_cookie_name: str = "as_refresh"
    refresh_cookie_secure: bool = True
    refresh_cookie_path: str = "/api/v1/auth"

    # --- Rate limiting ---------------------------------------------------
    login_rate_limit: int = Field(default=10, ge=1)
    login_rate_window_seconds: int = Field(default=300, ge=1)
    api_rate_limit: int = Field(default=120, ge=1)
    api_rate_window_seconds: int = Field(default=60, ge=1)

    # --- HTTP ------------------------------------------------------------
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    max_request_body_bytes: int = Field(default=1_048_576, ge=1024)

    # --- LLM providers (Phase 3) ----------------------------------------
    # Ordered fallback chain. "scripted" is a deterministic test/replay provider
    # and is refused when APP_ENV=prod.
    llm_providers: list[str] = Field(default_factory=lambda: ["gemini"])
    gemini_api_key: SecretStr | None = None
    # Verify current model IDs at https://ai.google.dev/gemini-api/docs/models
    gemini_model_fast: str = "gemini-3.5-flash-lite"
    gemini_model_strong: str = "gemini-3.5-flash"
    bedrock_region: str = "us-east-1"
    bedrock_model_fast: str | None = None
    bedrock_model_strong: str | None = None
    llm_timeout_seconds: float = Field(default=60.0, gt=0)
    llm_max_output_tokens: int = Field(default=4096, ge=256, le=65536)
    # USD per 1M tokens: {"model-id": [input_price, output_price]}. Models without a
    # configured price are costed at 0 and flagged price_known=false (never guessed).
    model_prices: dict[str, tuple[float, float]] = Field(default_factory=dict)

    # --- Execution budgets (blueprint §8.4) -----------------------------
    budget_max_subtasks: int = Field(default=8, ge=1, le=8)
    budget_max_handoffs: int = Field(default=20, ge=1)
    budget_max_tool_calls_per_subtask: int = Field(default=10, ge=1)
    budget_max_tool_calls: int = Field(default=40, ge=1)
    budget_max_tokens: int = Field(default=200_000, ge=1000)
    budget_max_cost_usd: float = Field(default=1.0, gt=0)
    budget_max_seconds: int = Field(default=900, ge=10)
    graph_recursion_limit: int = Field(default=80, ge=10)

    # --- Worker / queue --------------------------------------------------
    worker_concurrency: int = Field(default=2, ge=1, le=32)
    worker_poll_interval_s: float = Field(default=1.0, gt=0)
    job_lease_seconds: int = Field(default=120, ge=10)
    job_max_attempts: int = Field(default=3, ge=1)

    # --- MCP (Phase 4) ---------------------------------------------------
    mcp_token_private_key_path: Path = Path("secrets/mcp_token_private.pem")
    mcp_token_public_key_path: Path = Path("secrets/mcp_token_public.pem")
    mcp_token_issuer: str = "agenthive-worker"  # noqa: S105 - issuer name, not a secret
    mcp_token_ttl_seconds: int = Field(default=300, ge=30, le=900)
    mcp_database_url: str = "http://localhost:8101/mcp"
    mcp_files_url: str = "http://localhost:8102/mcp"
    mcp_analytics_url: str = "http://localhost:8103/mcp"
    mcp_research_url: str = "http://localhost:8104/mcp"
    mcp_notify_url: str = "http://localhost:8105/mcp"
    mcp_call_timeout_s: float = Field(default=30.0, gt=0)
    # Host headers MCP servers accept (DNS-rebinding protection); compose service names.
    mcp_allowed_hosts: list[str] = Field(
        default_factory=lambda: [
            "localhost:*",
            "127.0.0.1:*",
            "mcp-database:*",
            "mcp-files:*",
            "mcp-analytics:*",
            "mcp-research:*",
            "mcp-notify:*",
        ]
    )
    mcp_tool_rate_limit: int = Field(default=60, ge=1)  # calls per user per tool per minute
    # Read-only app-DB connection for MCP servers that resolve file IDs / approvals.
    mcp_app_db_url: SecretStr | None = None
    bizdata_allowed_schemas: list[str] = Field(default_factory=lambda: ["sales", "marketing"])
    bizdata_max_rows: int = Field(default=1000, ge=1, le=10000)
    bizdata_statement_timeout_ms: int = Field(default=8000, ge=100)
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str = "agenthive@localhost"
    notification_outbox: Path = Path("data/outbox")

    # --- Storage ---------------------------------------------------------
    storage_root: Path = Path("data/uploads")
    artifact_root: Path = Path("data/artifacts")
    max_upload_bytes: int = Field(default=25 * 1024 * 1024, ge=1024)

    # --- Research (Phase 4) ---------------------------------------------
    search_provider: str = "fixture"  # fixture | tavily | brave
    search_api_key: SecretStr | None = None
    search_fixture_path: Path = Path("eval/fixtures/search")
    research_domain_allowlist: list[str] = Field(default_factory=list)
    research_domain_denylist: list[str] = Field(default_factory=list)
    research_allow_http: bool = False

    # --- Memory (Phase 5) ------------------------------------------------
    qdrant_url: str | None = None  # None => embedded local mode at qdrant_path
    qdrant_path: Path = Path("data/qdrant")
    embedding_backend: str = "hashing"  # hashing | fastembed
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    memory_ttl_days: int = Field(default=180, ge=1)

    # --- Routing (Phase 6) -----------------------------------------------
    routing_mode: str = "baseline"  # baseline | shadow | adaptive
    routing_policy_path: Path = Path("data/policies/active.json")
    # ε-exploration among the safe arms in baseline/shadow mode (collects OPE data).
    routing_explore_epsilon: float = Field(default=0.0, ge=0.0, le=0.5)

    # --- Observability (Phase 7) ----------------------------------------
    otel_enabled: bool = False
    otel_exporter_otlp_endpoint: str = "http://localhost:4318"
    otel_service_name: str = "agenthive"
    trace_capture_bodies: str = "redacted"  # none | redacted | full

    @field_validator("log_level")
    @classmethod
    def _upper(cls, v: str) -> str:
        v = v.upper()
        if v not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"invalid log level {v!r}")
        return v

    @field_validator(
        "database_url", "bizdata_admin_url", "bizdata_url", "redis_url", "mcp_app_db_url"
    )
    @classmethod
    def _dsn_well_formed(cls, v: SecretStr | None) -> SecretStr | None:
        # docker-compose builds these URLs by pasting raw passwords from .env. A
        # password containing '@', ':' '/', '?' or '#' silently changes the host part
        # and surfaces later as a confusing DNS error, so fail early and say why.
        if v is None:
            return v
        raw = v.get_secret_value()
        netloc = raw.split("://", 1)[-1].split("/", 1)[0]
        if netloc.count("@") > 1 or "#" in raw or "?" in netloc:
            raise ValueError(
                "connection URL is malformed: a password probably contains a reserved "
                "character (@ : / ? #). Use only letters, digits and - _ . ~ in the "
                "*_PASSWORD values in .env, or percent-encode them."
            )
        return v

    @property
    def is_prod(self) -> bool:
        return self.app_env is AppEnv.PROD


@lru_cache
def get_settings() -> Settings:
    """Cached settings accessor (override via ``app.dependency_overrides`` in tests)."""
    return Settings()
