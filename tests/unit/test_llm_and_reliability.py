from __future__ import annotations

import pytest

from agenthive.config import Settings
from agenthive.domain.contracts import Plan, SoftReview
from agenthive.domain.errors import AppError, ErrorCode
from agenthive.llm.base import LLMRequest, Message
from agenthive.llm.client import Budget, LLMClient, build_llm_client, parse_structured
from agenthive.llm.providers import ScriptedProvider
from agenthive.reliability import BreakerState, CircuitBreaker, retry_async

REQ = LLMRequest(system="s", messages=[Message("user", "u")], response_model=SoftReview)
GOOD = {"score": 0.8}


class Clock:
    t = 0.0

    def __call__(self) -> float:
        return self.t


def test_breaker_opens_and_half_opens() -> None:
    clock = Clock()
    b = CircuitBreaker("x", failure_threshold=2, reset_after_s=10, clock=clock)
    b.record_failure()
    assert b.allow()
    b.record_failure()
    assert b.state is BreakerState.OPEN and not b.allow()
    clock.t = 11
    assert b.state is BreakerState.HALF_OPEN and b.allow()
    b.record_failure()  # failed probe re-opens
    assert b.state is BreakerState.OPEN
    clock.t = 30
    b.record_success()
    assert b.state is BreakerState.CLOSED


async def test_retry_only_retries_retryable() -> None:
    calls = {"n": 0}

    async def flaky() -> int:
        calls["n"] += 1
        if calls["n"] < 3:
            raise AppError(ErrorCode.UNAVAILABLE, "down")
        return 7

    async def nosleep(_: float) -> None:
        return None

    assert await retry_async(flaky, attempts=3, sleep=nosleep) == 7

    async def forbidden() -> int:
        calls["n"] += 1
        raise AppError(ErrorCode.FORBIDDEN, "no")

    calls["n"] = 0
    with pytest.raises(AppError):
        await retry_async(forbidden, attempts=3, sleep=nosleep)
    assert calls["n"] == 1


def test_parse_structured_strips_fences() -> None:
    assert parse_structured('```json\n{"score": 0.5}\n```', SoftReview).score == 0.5
    with pytest.raises(ValueError):
        parse_structured("not json", SoftReview)


async def test_structured_output_repair_once() -> None:
    replies = iter(['{"score": 7}', '{"score": 0.7}'])
    p = ScriptedProvider(lambda r: next(replies))
    resp = await LLMClient([p], retry_attempts=1).complete(REQ)
    assert resp.parsed.score == 0.7 and len(p.calls) == 2
    assert "invalid" in p.calls[1].messages[-1].content


async def test_fallback_to_second_provider_after_failure() -> None:
    bad = ScriptedProvider(lambda r: AppError(ErrorCode.UNAVAILABLE, "503"))
    bad.name = "primary"
    good = ScriptedProvider(lambda r: GOOD)
    resp = await LLMClient([bad, good], retry_attempts=1).complete(REQ)
    assert resp.fallback_used and resp.parsed.score == 0.8


async def test_validation_error_does_not_fall_back() -> None:
    bad = ScriptedProvider(lambda r: AppError(ErrorCode.VALIDATION, "bad request"))
    good = ScriptedProvider(lambda r: GOOD)
    with pytest.raises(AppError):
        await LLMClient([bad, good], retry_attempts=1).complete(REQ)
    assert not good.calls


async def test_open_breaker_skips_provider() -> None:
    bad = ScriptedProvider(lambda r: AppError(ErrorCode.UNAVAILABLE, "503"))
    bad.name = "primary"
    good = ScriptedProvider(lambda r: GOOD)
    client = LLMClient([bad, good], retry_attempts=1)
    for _ in range(5):
        await client.complete(REQ)
    n = len(bad.calls)
    await client.complete(REQ)
    assert len(bad.calls) == n  # breaker open: primary not attempted


async def test_budget_enforced_and_costs_only_when_priced() -> None:
    p = ScriptedProvider(lambda r: GOOD)
    client = LLMClient([p], prices={"scripted-fast": (1.0, 2.0)})
    budget = Budget(max_tokens=10_000, max_cost_usd=1.0)
    resp = await client.complete(REQ, budget=budget)
    assert resp.price_known and resp.cost_usd > 0 and budget.used_tokens > 0
    unpriced = await LLMClient([p]).complete(REQ)
    assert unpriced.cost_usd == 0 and not unpriced.price_known
    with pytest.raises(AppError) as exc:
        await client.complete(REQ, budget=Budget(max_tokens=1, max_cost_usd=1, used_tokens=5))
    assert exc.value.code is ErrorCode.BUDGET_EXCEEDED


def test_scripted_provider_refused_in_prod() -> None:
    s = Settings(app_env="prod", llm_providers=["scripted"])
    with pytest.raises(RuntimeError):
        build_llm_client(s, extra={"scripted": ScriptedProvider(lambda r: GOOD)})


def test_plan_schema_rejects_bad_plans() -> None:
    base = {"objective_restated": "x", "task_category": "research", "complexity": "low"}
    with pytest.raises(ValueError):
        Plan.model_validate(base | {"subtasks": []})
    st = {"id": "t1", "description": "do stuff here", "agent": "database", "expected_output": "x"}
    with pytest.raises(ValueError):
        Plan.model_validate(base | {"subtasks": [st, st]})
    with pytest.raises(ValueError):
        Plan.model_validate(base | {"subtasks": [st | {"agent": "shell"}]})
