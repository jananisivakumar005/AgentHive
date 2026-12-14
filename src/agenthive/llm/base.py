"""Provider-neutral LLM contracts.

Agents never import a vendor SDK. They build an ``LLMRequest`` (optionally with
a Pydantic ``response_model`` for structured output) and get back a validated
object plus exact token usage, so cost accounting and budgets are uniform.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from pydantic import BaseModel

Tier = Literal["fast", "strong"]


@dataclass(frozen=True, slots=True)
class Message:
    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True, slots=True)
class LLMRequest:
    system: str
    messages: list[Message]
    tier: Tier = "fast"
    response_model: type[BaseModel] | None = None
    max_output_tokens: int | None = None
    temperature: float = 0.0
    # Free-form tags for tracing and replay lookup (agent, node, subtask).
    tags: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProviderResponse:
    text: str
    tokens_in: int
    tokens_out: int
    model: str
    raw_finish_reason: str | None = None


@dataclass(frozen=True, slots=True)
class LLMResponse:
    text: str
    parsed: Any
    tokens_in: int
    tokens_out: int
    model: str
    provider: str
    latency_ms: int
    cost_usd: float
    price_known: bool
    fallback_used: bool


class LLMProvider(Protocol):
    name: str

    def model_for(self, tier: Tier) -> str | None:
        """Model ID for a tier, or None if this provider can't serve it."""

    async def generate(self, request: LLMRequest, model: str) -> ProviderResponse:
        """Single call. Raise ``AppError`` with a classified code on failure."""
