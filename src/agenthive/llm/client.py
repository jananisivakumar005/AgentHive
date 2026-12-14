"""LLM client: fallback chain, retries, circuit breakers, budgets, cost accounting.

Flow for one ``complete()``:

    budget pre-check -> for provider in chain (skipping open breakers):
        retry transient errors with backoff -> parse/validate structured output
        (one repair attempt with the validation error) -> record usage
    -> raise the last classified error if every provider failed.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError

from agenthive.config import AppEnv, Settings
from agenthive.domain.errors import AppError, ErrorCode
from agenthive.llm.base import (
    LLMProvider,
    LLMRequest,
    LLMResponse,
    Message,
    ProviderResponse,
)
from agenthive.llm.providers import BedrockProvider, GeminiProvider
from agenthive.logging_config import get_logger
from agenthive.reliability import CircuitBreaker, retry_async
from agenthive.telemetry import record_llm_span, span

log = get_logger(__name__)

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)

UsageSink = Callable[[LLMResponse, LLMRequest], Awaitable[None]]


@dataclass
class Budget:
    """Per-execution hard budget. Shared by every LLM call in the execution."""

    max_tokens: int
    max_cost_usd: float
    used_tokens: int = 0
    used_cost_usd: float = 0.0

    def check(self) -> None:
        if self.used_tokens >= self.max_tokens:
            raise AppError(
                ErrorCode.BUDGET_EXCEEDED,
                f"token budget exhausted ({self.used_tokens}/{self.max_tokens})",
            )
        if self.used_cost_usd >= self.max_cost_usd:
            raise AppError(
                ErrorCode.BUDGET_EXCEEDED, f"cost budget exhausted (${self.used_cost_usd:.4f})"
            )

    def add(self, tokens: int, cost: float) -> None:
        self.used_tokens += tokens
        self.used_cost_usd += cost


@dataclass
class LLMClient:
    providers: list[LLMProvider]
    prices: dict[str, tuple[float, float]] = field(default_factory=dict)
    retry_attempts: int = 3
    capture: str = "none"  # trace body capture: none | redacted | full
    _breakers: dict[str, CircuitBreaker] = field(default_factory=dict)

    def _breaker(self, key: str) -> CircuitBreaker:
        if key not in self._breakers:
            self._breakers[key] = CircuitBreaker(name=key, failure_threshold=5, reset_after_s=30)
        return self._breakers[key]

    def cost(self, model: str, tokens_in: int, tokens_out: int) -> tuple[float, bool]:
        price = self.prices.get(model)
        if price is None:
            return 0.0, False
        return round(tokens_in / 1e6 * price[0] + tokens_out / 1e6 * price[1], 8), True

    async def complete(
        self,
        request: LLMRequest,
        *,
        budget: Budget | None = None,
        on_usage: UsageSink | None = None,
    ) -> LLMResponse:
        if budget is not None:
            budget.check()
        last_error: AppError | None = None
        for index, provider in enumerate(self.providers):
            model = provider.model_for(request.tier)
            if not model:
                continue
            breaker = self._breaker(f"{provider.name}:{model}")
            if not breaker.allow():
                log.info("llm.skip_open_breaker", provider=provider.name, model=model)
                continue
            try:
                with span(
                    "llm.complete",
                    agent=request.tags.get("agent"),
                    subtask=request.tags.get("subtask"),
                ) as sp:
                    response = await self._call_with_repair(
                        provider, model, request, fallback=index > 0
                    )
                    record_llm_span(
                        sp,
                        provider=provider.name,
                        model=model,
                        tokens_in=response.tokens_in,
                        tokens_out=response.tokens_out,
                        cost=response.cost_usd,
                        fallback=response.fallback_used,
                        prompt=request.messages[-1].content if request.messages else None,
                        completion=response.text,
                        capture=self.capture,
                    )
            except AppError as exc:
                if exc.retryable:
                    breaker.record_failure()
                last_error = exc
                log.warning(
                    "llm.provider_failed", provider=provider.name, model=model, code=exc.code.value
                )
                if exc.code in (ErrorCode.VALIDATION, ErrorCode.BUDGET_EXCEEDED):
                    raise  # a different provider won't fix a bad request
                continue
            breaker.record_success()
            if budget is not None:
                budget.add(response.tokens_in + response.tokens_out, response.cost_usd)
            if on_usage is not None:
                await on_usage(response, request)
            return response
        raise last_error or AppError(ErrorCode.UNAVAILABLE, "no LLM provider available")

    async def _call_with_repair(
        self, provider: LLMProvider, model: str, request: LLMRequest, *, fallback: bool
    ) -> LLMResponse:
        start = time.perf_counter()
        tokens_in = tokens_out = 0
        current = request
        for repair in range(2):
            req_now = current

            async def call(r: LLMRequest = req_now) -> ProviderResponse:
                return await provider.generate(r, model)

            raw = await retry_async(call, attempts=self.retry_attempts)
            tokens_in += raw.tokens_in
            tokens_out += raw.tokens_out
            try:
                parsed = parse_structured(raw.text, request.response_model)
            except (ValidationError, ValueError) as exc:
                if repair == 1:
                    raise AppError(
                        ErrorCode.PROVIDER_ERROR,
                        "model returned invalid structured output twice",
                        retryable=False,
                    ) from exc
                log.info("llm.structured_repair", model=model)
                current = LLMRequest(
                    system=request.system,
                    messages=[
                        *request.messages,
                        Message("assistant", raw.text[:4000]),
                        Message(
                            "user",
                            "Your previous reply was invalid: "
                            f"{_short_error(exc)}. Reply again with corrected JSON "
                            "only.",
                        ),
                    ],
                    tier=request.tier,
                    response_model=request.response_model,
                    max_output_tokens=request.max_output_tokens,
                    temperature=request.temperature,
                    tags=request.tags,
                )
                continue
            cost, known = self.cost(model, tokens_in, tokens_out)
            return LLMResponse(
                text=raw.text,
                parsed=parsed,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                model=model,
                provider=provider.name,
                latency_ms=int((time.perf_counter() - start) * 1000),
                cost_usd=cost,
                price_known=known,
                fallback_used=fallback,
            )
        raise AppError(ErrorCode.INTERNAL, "unreachable")  # pragma: no cover


def parse_structured(text: str, model: type[BaseModel] | None) -> Any:
    if model is None:
        return text
    cleaned = _FENCE.sub("", text.strip())
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"not valid JSON: {exc.msg}") from exc
    return model.model_validate(data)


def _short_error(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:5])
    return str(exc)[:300]


def build_llm_client(settings: Settings, extra: dict[str, LLMProvider] | None = None) -> LLMClient:
    """Build the provider chain from settings. ``extra`` injects e.g. a scripted provider."""
    available: dict[str, LLMProvider] = dict(extra or {})
    if "gemini" in settings.llm_providers and settings.gemini_api_key is not None:
        available["gemini"] = GeminiProvider(
            settings.gemini_api_key.get_secret_value(),
            settings.gemini_model_fast,
            settings.gemini_model_strong,
            settings.llm_timeout_seconds,
            settings.llm_max_output_tokens,
        )
    if "bedrock" in settings.llm_providers and settings.bedrock_model_fast:
        available["bedrock"] = BedrockProvider(
            settings.bedrock_region,
            settings.bedrock_model_fast,
            settings.bedrock_model_strong,
            settings.llm_timeout_seconds,
            settings.llm_max_output_tokens,
        )
    chain = [available[n] for n in settings.llm_providers if n in available]
    if settings.app_env is AppEnv.PROD and any(p.name == "scripted" for p in chain):
        raise RuntimeError("the scripted provider is not allowed in production")
    if not chain:
        log.warning("llm.no_providers_configured", requested=settings.llm_providers)
    return LLMClient(
        providers=chain,
        prices=dict(settings.model_prices),
        capture=settings.trace_capture_bodies if settings.otel_enabled else "none",
    )
