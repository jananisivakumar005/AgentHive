"""Contextual bandits over pre-approved execution strategies (blueprint §13).

All policies output an arm *and its propensity* (probability of choosing it),
which off-policy evaluation needs. Arms are fixed ``StrategyConfig`` IDs; a
policy can never construct a new strategy or touch permissions/budgets.

* ``EpsilonGreedy``  — per-arm ridge regression + uniform exploration.
* ``LinUCB``         — disjoint LinUCB (Li et al., 2010); greedy on UCB, mixed with
                       ε-uniform so every arm keeps non-zero propensity.
* ``LinTS``          — linear Thompson sampling; propensity estimated by Monte
                       Carlo over posterior draws (seeded, reproducible).
"""

from __future__ import annotations

import math
import zlib
from dataclasses import dataclass, field
from typing import Any, ClassVar

import numpy as np

from agenthive.domain.contracts import Arm

ARMS: tuple[Arm, ...] = (Arm.ECONOMY, Arm.BALANCED, Arm.THOROUGH)
CATEGORIES = ("business_analytics", "research", "document_analysis", "data_processing", "mixed")
COMPLEXITY = {"low": 0.0, "medium": 0.5, "high": 1.0}
DIM = 12


def featurize(ctx: dict[str, Any]) -> np.ndarray:
    x = np.zeros(DIM)
    x[0] = 1.0  # bias
    cat = ctx.get("task_category")
    if cat in CATEGORIES:
        x[1 + CATEGORIES.index(cat)] = 1.0
    x[6] = COMPLEXITY.get(str(ctx.get("complexity")), 0.5)
    x[7] = min(float(ctx.get("n_subtasks", 1)), 8.0) / 8.0
    x[8] = float(bool(ctx.get("has_files")))
    x[9] = float(bool(ctx.get("needs_db")))
    x[10] = float(bool(ctx.get("needs_web")))
    x[11] = math.log1p(float(ctx.get("objective_len", 200))) / math.log1p(4000)
    return x


def baseline_from_x(x: np.ndarray) -> int:
    """The deterministic baseline rule expressed on the feature vector."""
    from agenthive.routing.baseline import baseline_arm

    complexity = {0.0: "low", 0.5: "medium", 1.0: "high"}.get(round(float(x[6]), 1), "medium")
    n = round(float(x[7]) * 8)
    return ARMS.index(baseline_arm("", complexity, n))


@dataclass
class _Ridge:
    """Per-arm ridge regression sufficient statistics."""

    lam: float = 1.0
    A: np.ndarray = field(default_factory=lambda: np.eye(DIM))
    b: np.ndarray = field(default_factory=lambda: np.zeros(DIM))
    n: int = 0

    def __post_init__(self) -> None:
        self.A = np.eye(DIM) * self.lam

    def update(self, x: np.ndarray, r: float, w: float = 1.0) -> None:
        self.A += w * np.outer(x, x)
        self.b += w * r * x
        self.n += 1

    @property
    def theta(self) -> np.ndarray:
        return np.linalg.solve(self.A, self.b)

    def to_dict(self) -> dict[str, Any]:
        return {"A": self.A.tolist(), "b": self.b.tolist(), "n": self.n, "lam": self.lam}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> _Ridge:
        r = cls(lam=d["lam"])
        r.A, r.b, r.n = np.array(d["A"]), np.array(d["b"]), int(d["n"])
        return r


@dataclass
class Policy:
    name: ClassVar[str] = "base"
    epsilon: float = 0.05
    seed: int = 0
    models: dict[str, _Ridge] = field(default_factory=lambda: {a.value: _Ridge() for a in ARMS})

    def probabilities(self, x: np.ndarray) -> np.ndarray:
        raise NotImplementedError

    def predict(self, x: np.ndarray) -> np.ndarray:
        return np.array([self.models[a.value].theta @ x for a in ARMS])

    def choose(self, x: np.ndarray, rng: np.random.Generator) -> tuple[Arm, float]:
        p = self.probabilities(x)
        i = int(rng.choice(len(ARMS), p=p))
        return ARMS[i], float(p[i])

    def update(self, x: np.ndarray, arm: str, reward: float, weight: float = 1.0) -> None:
        self.models[arm].update(x, reward, weight)

    def _mix(self, greedy_index: int) -> np.ndarray:
        k = len(ARMS)
        p = np.full(k, self.epsilon / k)
        p[greedy_index] += 1 - self.epsilon
        return p

    def to_dict(self) -> dict[str, Any]:
        return {
            "algorithm": self.name,
            "epsilon": self.epsilon,
            "seed": self.seed,
            "params": self.extra_params(),
            "models": {k: m.to_dict() for k, m in self.models.items()},
        }

    def extra_params(self) -> dict[str, Any]:
        return {}


@dataclass
class EpsilonGreedy(Policy):
    name: ClassVar[str] = "epsilon_greedy"
    epsilon: float = 0.1

    def probabilities(self, x: np.ndarray) -> np.ndarray:
        return self._mix(int(np.argmax(self.predict(x))))


@dataclass
class LinUCB(Policy):
    name: ClassVar[str] = "linucb"
    alpha: float = 0.5

    def ucb(self, x: np.ndarray) -> np.ndarray:
        out = []
        for a in ARMS:
            m = self.models[a.value]
            a_inv = np.linalg.inv(m.A)
            out.append(m.theta @ x + self.alpha * math.sqrt(float(x @ a_inv @ x)))
        return np.array(out)

    def probabilities(self, x: np.ndarray) -> np.ndarray:
        return self._mix(int(np.argmax(self.ucb(x))))

    def extra_params(self) -> dict[str, Any]:
        return {"alpha": self.alpha}


@dataclass
class LinTS(Policy):
    name: ClassVar[str] = "lints"
    v: float = 0.05  # posterior scale ~ reward noise; 0.3 over-explored in simulation
    mc_samples: int = 300

    def _draws(self, x: np.ndarray, rng: np.random.Generator, n: int) -> np.ndarray:
        cols = []
        for a in ARMS:
            m = self.models[a.value]
            cov = self.v**2 * np.linalg.inv(m.A)
            mean = float(m.theta @ x)
            sd = math.sqrt(max(float(x @ cov @ x), 1e-12))
            cols.append(rng.normal(mean, sd, size=n))
        return np.stack(cols, axis=1)

    def probabilities(self, x: np.ndarray) -> np.ndarray:
        # crc32 (not hash()) so propensities are reproducible across processes.
        rng = np.random.default_rng(self.seed + zlib.crc32(x.tobytes()))
        wins = (
            np.bincount(
                np.argmax(self._draws(x, rng, self.mc_samples), axis=1), minlength=len(ARMS)
            )
            / self.mc_samples
        )
        k = len(ARMS)
        return (1 - self.epsilon) * wins + self.epsilon / k

    def extra_params(self) -> dict[str, Any]:
        return {"v": self.v, "mc_samples": self.mc_samples}


ALGORITHMS: dict[str, type[Policy]] = {
    "epsilon_greedy": EpsilonGreedy,
    "linucb": LinUCB,
    "lints": LinTS,
}


def policy_from_dict(d: dict[str, Any]) -> Policy:
    cls = ALGORITHMS[d["algorithm"]]
    p = cls(epsilon=d["epsilon"], seed=d.get("seed", 0), **d.get("params", {}))
    p.models = {k: _Ridge.from_dict(v) for k, v in d["models"].items()}
    return p
