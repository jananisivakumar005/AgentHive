"""Concrete providers: Gemini (primary), Bedrock (optional), Scripted (tests/replay)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

from agenthive.domain.errors import AppError, ErrorCode
from agenthive.llm.base import LLMRequest, ProviderResponse, Tier

JSON_INSTRUCTION = (
    "\n\nRespond with a single JSON object that validates against this JSON Schema. "
    "Output JSON only, no prose, no code fences.\nSchema:\n{schema}"
)


def _classify_status(status: int | None) -> ErrorCode:
    if status == 429:
        return ErrorCode.RATE_LIMITED
    if status is not None and status >= 500:
        return ErrorCode.UNAVAILABLE
    if status in (400, 404, 422):
        return ErrorCode.VALIDATION
    if status in (401, 403):
        return ErrorCode.FORBIDDEN
    return ErrorCode.PROVIDER_ERROR


class GeminiProvider:
    """Google Gemini via the official ``google-genai`` SDK (async client)."""

    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model_fast: str,
        model_strong: str,
        timeout_s: float,
        max_output_tokens: int,
    ) -> None:
        from google import genai  # local import: optional at import time

        self._client = genai.Client(api_key=api_key)
        self._models = {"fast": model_fast, "strong": model_strong}
        self._timeout = timeout_s
        self._max_out = max_output_tokens

    def model_for(self, tier: Tier) -> str | None:
        return self._models.get(tier)

    async def generate(self, request: LLMRequest, model: str) -> ProviderResponse:
        from google.genai import errors as genai_errors
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=request.system,
            temperature=request.temperature,
            max_output_tokens=request.max_output_tokens or self._max_out,
        )
        if request.response_model is not None:
            config.response_mime_type = "application/json"
            config.response_json_schema = request.response_model.model_json_schema()
        contents = [
            types.Content(
                role="model" if m.role == "assistant" else "user",
                parts=[types.Part(text=m.content)],
            )
            for m in request.messages
        ]
        try:
            resp = await asyncio.wait_for(
                self._client.aio.models.generate_content(
                    model=model, contents=contents, config=config
                ),
                timeout=self._timeout,
            )
        except TimeoutError as exc:
            raise AppError(ErrorCode.TIMEOUT, f"gemini timeout after {self._timeout}s") from exc
        except genai_errors.APIError as exc:
            raise AppError(
                _classify_status(getattr(exc, "code", None)),
                f"gemini error {getattr(exc, 'code', '?')}",
            ) from exc
        usage = resp.usage_metadata
        finish = None
        if resp.candidates:
            finish = str(resp.candidates[0].finish_reason)
        return ProviderResponse(
            text=resp.text or "",
            tokens_in=int(getattr(usage, "prompt_token_count", 0) or 0),
            tokens_out=int(getattr(usage, "candidates_token_count", 0) or 0),
            model=model,
            raw_finish_reason=finish,
        )


class BedrockProvider:
    """AWS Bedrock Converse API. Requires the optional ``aws`` extra (boto3)."""

    name = "bedrock"

    def __init__(
        self,
        region: str,
        model_fast: str | None,
        model_strong: str | None,
        timeout_s: float,
        max_output_tokens: int,
    ) -> None:
        try:
            import boto3
            from botocore.config import Config
        except ImportError as exc:  # pragma: no cover - depends on install extras
            raise RuntimeError("install the 'aws' extra to use Bedrock") from exc
        self._client = boto3.client(
            "bedrock-runtime",
            region_name=region,
            config=Config(read_timeout=timeout_s, retries={"max_attempts": 1}),
        )
        self._models = {"fast": model_fast, "strong": model_strong}
        self._max_out = max_output_tokens

    def model_for(self, tier: Tier) -> str | None:
        return self._models.get(tier)

    async def generate(self, request: LLMRequest, model: str) -> ProviderResponse:
        system = request.system
        if request.response_model is not None:
            system += JSON_INSTRUCTION.format(
                schema=json.dumps(request.response_model.model_json_schema())
            )
        messages = [{"role": m.role, "content": [{"text": m.content}]} for m in request.messages]

        def _call() -> dict[str, Any]:
            result: dict[str, Any] = self._client.converse(
                modelId=model,
                system=[{"text": system}],
                messages=messages,
                inferenceConfig={
                    "maxTokens": request.max_output_tokens or self._max_out,
                    "temperature": request.temperature,
                },
            )
            return result

        try:
            out = await asyncio.to_thread(_call)
        except Exception as exc:
            status = (
                getattr(getattr(exc, "response", {}), "get", lambda *_: None)("ResponseMetadata")
                or {}
            )
            raise AppError(
                _classify_status(status.get("HTTPStatusCode")),
                f"bedrock error: {type(exc).__name__}",
            ) from exc
        text = "".join(b.get("text", "") for b in out["output"]["message"]["content"])
        usage = out.get("usage", {})
        return ProviderResponse(
            text=text,
            tokens_in=int(usage.get("inputTokens", 0)),
            tokens_out=int(usage.get("outputTokens", 0)),
            model=model,
            raw_finish_reason=out.get("stopReason"),
        )


ScriptFn = Callable[[LLMRequest], str | dict[str, Any] | BaseException]


class ScriptedProvider:
    """Deterministic provider for tests and replay-mode evaluation.

    It does NOT pretend to be a model: responses come from a script function
    (or a recorded cassette) and token counts are estimated from text length.
    Refused when APP_ENV=prod (see ``build_llm_client``).
    """

    name = "scripted"

    def __init__(self, script: ScriptFn) -> None:
        self._script = script
        self.calls: list[LLMRequest] = []

    def model_for(self, tier: Tier) -> str | None:
        return f"scripted-{tier}"

    async def generate(self, request: LLMRequest, model: str) -> ProviderResponse:
        self.calls.append(request)
        out = self._script(request)
        if isinstance(out, BaseException):
            raise out
        text = out if isinstance(out, str) else json.dumps(out)
        prompt_chars = len(request.system) + sum(len(m.content) for m in request.messages)
        return ProviderResponse(
            text=text, tokens_in=prompt_chars // 4, tokens_out=max(1, len(text) // 4), model=model
        )
