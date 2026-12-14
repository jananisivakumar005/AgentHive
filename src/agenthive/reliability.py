"""Retry with exponential backoff + jitter, and a circuit breaker (blueprint §14.6)."""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum

from agenthive.domain.errors import AppError, ErrorCode
from agenthive.logging_config import get_logger

log = get_logger(__name__)


class BreakerState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class CircuitBreaker:
    """Opens after ``failure_threshold`` consecutive failures; probes after ``reset_after``."""

    name: str
    failure_threshold: int = 5
    reset_after_s: float = 30.0
    clock: Callable[[], float] = time.monotonic
    _failures: int = field(default=0, init=False)
    _opened_at: float | None = field(default=None, init=False)

    @property
    def state(self) -> BreakerState:
        if self._opened_at is None:
            return BreakerState.CLOSED
        if self.clock() - self._opened_at >= self.reset_after_s:
            return BreakerState.HALF_OPEN
        return BreakerState.OPEN

    def allow(self) -> bool:
        return self.state is not BreakerState.OPEN

    def record_success(self) -> None:
        self._failures = 0
        self._opened_at = None

    def record_failure(self) -> None:
        self._failures += 1
        if self.state is BreakerState.HALF_OPEN or self._failures >= self.failure_threshold:
            if self._opened_at is None or self.state is BreakerState.HALF_OPEN:
                log.warning("circuit.open", breaker=self.name, failures=self._failures)
            self._opened_at = self.clock()


def backoff_delay(attempt: int, *, base: float = 0.5, cap: float = 8.0) -> float:
    """Full-jitter exponential backoff (AWS architecture blog variant)."""
    return random.uniform(0, min(cap, base * (2**attempt)))  # noqa: S311 - jitter, not crypto # nosec B311 - backoff jitter, not cryptographic


async def retry_async[T](
    fn: Callable[[], Awaitable[T]],
    *,
    attempts: int = 3,
    base_delay: float = 0.5,
    max_delay: float = 8.0,
    is_retryable: Callable[[BaseException], bool] | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    """Run ``fn`` with bounded retries. Only retryable errors are retried."""

    def _default(exc: BaseException) -> bool:
        if isinstance(exc, AppError):
            return exc.retryable
        return isinstance(exc, TimeoutError | ConnectionError)

    check = is_retryable or _default
    last: BaseException | None = None
    for attempt in range(attempts):
        try:
            return await fn()
        except Exception as exc:
            last = exc
            if not check(exc) or attempt == attempts - 1:
                raise
            delay = backoff_delay(attempt, base=base_delay, cap=max_delay)
            log.info(
                "retry.scheduled",
                attempt=attempt + 1,
                delay_s=round(delay, 2),
                error=type(exc).__name__,
            )
            await sleep(delay)
    raise AppError(ErrorCode.INTERNAL, "retry loop exhausted") from last  # pragma: no cover
