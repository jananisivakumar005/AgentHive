"""OpenTelemetry setup and span helpers (blueprint §17).

Disabled unless ``OTEL_ENABLED=true``; then spans are exported over OTLP/HTTP to
the collector, which fans out to Langfuse (and anything else). With telemetry
off, ``span()`` is a cheap no-op so instrumented code paths stay identical.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from typing import Any

from opentelemetry import propagate, trace
from opentelemetry.trace import Span, Status, StatusCode

from agenthive.config import Settings
from agenthive.logging_config import get_logger

log = get_logger(__name__)
_TRACER_NAME = "agenthive"
_configured = False


def setup_telemetry(settings: Settings, service_name: str) -> None:
    global _configured  # noqa: PLW0603 - process-wide one-time init
    if _configured or not settings.otel_enabled:
        return
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(
        resource=Resource.create(
            {"service.name": service_name, "deployment.environment": settings.app_env.value}
        )
    )
    endpoint = settings.otel_exporter_otlp_endpoint.rstrip("/") + "/v1/traces"
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    trace.set_tracer_provider(provider)
    _configured = True
    log.info("telemetry.enabled", endpoint=endpoint, service=service_name)


def tracer() -> trace.Tracer:
    return trace.get_tracer(_TRACER_NAME)


@contextlib.contextmanager
def span(name: str, **attributes: Any) -> Iterator[Span]:
    with tracer().start_as_current_span(name) as sp:
        for k, v in attributes.items():
            if v is not None:
                sp.set_attribute(k, v if isinstance(v, str | int | float | bool) else str(v))
        try:
            yield sp
        except Exception as exc:
            sp.set_status(Status(StatusCode.ERROR, type(exc).__name__))
            raise


def record_llm_span(
    sp: Span,
    *,
    provider: str,
    model: str,
    tokens_in: int,
    tokens_out: int,
    cost: float,
    fallback: bool,
    prompt: str | None,
    completion: str | None,
    capture: str,
) -> None:
    """GenAI semantic-convention attributes (Langfuse maps these to generations)."""
    sp.set_attribute("gen_ai.system", provider)
    sp.set_attribute("gen_ai.request.model", model)
    sp.set_attribute("gen_ai.usage.input_tokens", tokens_in)
    sp.set_attribute("gen_ai.usage.output_tokens", tokens_out)
    sp.set_attribute("agenthive.cost_usd", cost)
    sp.set_attribute("agenthive.fallback_used", fallback)
    if capture == "none":
        return
    from agenthive.guardrails.output import scrub

    for key, text in (("gen_ai.prompt", prompt), ("gen_ai.completion", completion)):
        if text:
            body = text[:4000]
            if capture == "redacted":
                body = scrub(body)[0]
            sp.set_attribute(key, body)


class TraceContextMiddleware:
    """ASGI: continue the caller's trace (W3C traceparent) for each HTTP request."""

    def __init__(self, app: Any, name: str) -> None:
        self.app = app
        self.name = name

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        from opentelemetry import context as otel_context

        headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope.get("headers", [])}
        token = otel_context.attach(extract_context(headers))
        try:
            with tracer().start_as_current_span(
                f"{self.name} {scope.get('method')} {scope.get('path')}"
            ):
                await self.app(scope, receive, send)
        finally:
            otel_context.detach(token)


def inject_headers(headers: dict[str, str]) -> dict[str, str]:
    """Add W3C traceparent so MCP server spans join the caller's trace."""
    propagate.inject(headers)
    return headers


def extract_context(headers: dict[str, str]) -> Any:
    return propagate.extract(headers)
