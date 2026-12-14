"""Off-policy evaluation from logged bandit data (blueprint §13.6).

Given logs (x, a, p, r) collected by a *logging* policy with known propensities p,
estimate the value a *target* policy would have achieved — without deploying it.

* IPS   — inverse propensity scoring (unbiased, high variance).
* SNIPS — self-normalised IPS (small bias, lower variance).
* DR    — doubly robust: reward model + IPS correction of its residuals.

Bootstrap percentile intervals quantify uncertainty. A policy is only promoted if
its lower CI bound beats the baseline's point estimate.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from agenthive.routing.bandits import ARMS, _Ridge

TargetProbs = Callable[[np.ndarray], np.ndarray]  # x -> probability per arm


@dataclass(frozen=True, slots=True)
class Logged:
    X: np.ndarray  # (n, d)
    arms: np.ndarray  # (n,) arm index
    propensities: np.ndarray  # (n,)
    rewards: np.ndarray  # (n,)


@dataclass(frozen=True, slots=True)
class Estimate:
    value: float
    ci_low: float
    ci_high: float
    n: int


def _target_probs(logged: Logged, target: TargetProbs) -> np.ndarray:
    return np.array([target(x) for x in logged.X])  # (n, k)


def _reward_model(logged: Logged) -> np.ndarray:
    models = {i: _Ridge() for i in range(len(ARMS))}
    for x, a, r in zip(logged.X, logged.arms, logged.rewards, strict=True):
        models[int(a)].update(x, float(r))
    return np.array([[models[i].theta @ x for i in range(len(ARMS))] for x in logged.X])


def ips_terms(logged: Logged, pi: np.ndarray) -> np.ndarray:
    w = pi[np.arange(len(logged.arms)), logged.arms] / logged.propensities
    out: np.ndarray = w * logged.rewards
    return out


def _bootstrap(
    terms_fn: Callable[[np.ndarray], float], n: int, seed: int, reps: int = 500
) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    vals = [terms_fn(rng.integers(0, n, n)) for _ in range(reps)]
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def evaluate(logged: Logged, target: TargetProbs, *, seed: int = 0) -> dict[str, Estimate]:
    n = len(logged.rewards)
    if n == 0:
        raise ValueError("no logged data")
    pi = _target_probs(logged, target)
    w = pi[np.arange(n), logged.arms] / logged.propensities
    q_hat = _reward_model(logged)
    q_logged = q_hat[np.arange(n), logged.arms]
    dm = (pi * q_hat).sum(axis=1)

    def ips(idx: np.ndarray) -> float:
        return float(np.mean(w[idx] * logged.rewards[idx]))

    def snips(idx: np.ndarray) -> float:
        return float(np.sum(w[idx] * logged.rewards[idx]) / max(np.sum(w[idx]), 1e-12))

    def dr(idx: np.ndarray) -> float:
        return float(np.mean(dm[idx] + w[idx] * (logged.rewards[idx] - q_logged[idx])))

    all_idx = np.arange(n)
    out = {}
    for name, fn in (("ips", ips), ("snips", snips), ("dr", dr)):
        lo, hi = _bootstrap(fn, n, seed)
        out[name] = Estimate(value=fn(all_idx), ci_low=lo, ci_high=hi, n=n)
    return out


def deterministic_target(choose: Callable[[np.ndarray], int]) -> TargetProbs:
    def probs(x: np.ndarray) -> np.ndarray:
        p = np.zeros(len(ARMS))
        p[choose(x)] = 1.0
        return p

    return probs
