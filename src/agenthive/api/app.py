"""FastAPI application factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from agenthive import __version__
from agenthive.api.container import Container
from agenthive.api.errors import register_error_handlers
from agenthive.api.middleware import BodySizeLimitMiddleware, CorrelationIdMiddleware
from agenthive.api.routers import auth, health, insights, misc, tasks, users
from agenthive.config import Settings, get_settings
from agenthive.logging_config import configure_logging, get_logger
from agenthive.telemetry import TraceContextMiddleware, setup_telemetry

API_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None, container: Container | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, json=settings.log_json)
    log = get_logger("agenthive.app")
    setup_telemetry(settings, "agenthive-api")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        owned = container is None
        app.state.container = container or Container.build(settings)
        log.info("app.startup", env=settings.app_env.value, version=__version__)
        try:
            yield
        finally:
            if owned:
                await app.state.container.aclose()
            log.info("app.shutdown")

    docs = settings.enable_docs and not settings.is_prod
    app = FastAPI(
        title="AgentHive API",
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs else None,
    )

    # Order: last added runs first. Correlation ID must wrap everything.
    app.add_middleware(
        BodySizeLimitMiddleware,
        max_bytes=settings.max_request_body_bytes,
        overrides={f"{API_PREFIX}/files": settings.max_upload_bytes + 65536},
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )
    app.add_middleware(CorrelationIdMiddleware)
    app.add_middleware(TraceContextMiddleware, name="api")

    register_error_handlers(app)
    app.include_router(health.router)
    for r in (
        auth.router,
        users.router,
        tasks.router,
        misc.approvals,
        misc.files,
        misc.agents,
        insights.metrics,
        insights.evaluations,
        insights.routing,
        insights.memory,
        insights.jobs,
    ):
        app.include_router(r, prefix=API_PREFIX)
    return app
