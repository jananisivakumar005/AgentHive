"""Simulation mode (blueprint §13.6): a synthetic environment with KNOWN rewards.

Real feedback data for a single-developer deployment will be scarce, so the
learning and evaluation code is validated here first:
* contexts are sampled from a plausible task distribution,
* each arm's true expected reward is a known function of the context
  (thorough helps complex/multi-agent work but costs more; economy wins on
  simple tasks), plus noise,
* data is logged under an ε-exploring baseline, policies are trained offline,
  and OPE estimates are compared with the TRUE policy values.

Every number produced here is labelled ``simulation`` — it shows the
machinery works, not that AgentHive's real routing improved.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from agenthive.routing.bandits import (
    ARMS,
    CATEGORIES,
    EpsilonGreedy,
    LinTS,
    LinUCB,
    Policy,
    baseline_from_x,
    featurize,
)
from agenthive.routing.baseline import baseline_arm
from agenthive.routing.ope import Logged, deterministic_target, evaluate


def sample_context(rng: np.random.Generator) -> dict[str, Any]:
    cat = str(rng.choice(CATEGORIES, p=[0.35, 0.15, 0.15, 0.2, 0.15]))
    complexity = str(rng.choice(["low", "medium", "high"], p=[0.35, 0.45, 0.2]))
    n = int(np.clip(rng.poisson({"low": 1.5, "medium": 3, "high": 5}[complexity]), 1, 8))
    return {
        "task_category": cat,
        "complexity": complexity,
        "n_subtasks": n,
        "has_files": bool(rng.random() < 0.3),
        "needs_db": bool(rng.random() < 0.6),
        "needs_web": bool(rng.random() < 0.3),
        "objective_len": int(rng.integers(40, 1500)),
    }


def true_reward(ctx: dict[str, Any], arm_index: int) -> float:
    """Ground-truth expected reward (unknown to the policies)."""
    c = {"low": 0.0, "medium": 0.5, "high": 1.0}[ctx["complexity"]]
    n = ctx["n_subtasks"] / 8
    hard = 0.6 * c + 0.4 * n + (0.15 if ctx["needs_web"] else 0)
    quality = [0.75 - 0.45 * hard, 0.80 - 0.25 * hard, 0.82 - 0.05 * hard][arm_index]
    cost = [0.05, 0.15, 0.35][arm_index] * (0.5 + n)
    return float(0.45 * quality + 0.2 * 0.95 - 0.15 * 0.3 - 0.15 * cost)


@dataclass
class SimulationResult:
    n_logged: int
    epsilon_logging: float
    true_values: dict[str, float]
    ope: dict[str, dict[str, dict[str, float]]]
    arm_share: dict[str, dict[str, float]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": "simulation",
            "n_logged": self.n_logged,
            "epsilon_logging": self.epsilon_logging,
            "true_values": self.true_values,
            "ope": self.ope,
            "arm_share": self.arm_share,
            "note": "Synthetic environment with known rewards. Not a real-world result.",
        }


def _baseline_index(ctx: dict[str, Any]) -> int:
    return ARMS.index(baseline_arm(ctx["task_category"], ctx["complexity"], ctx["n_subtasks"]))


def run_simulation(
    n: int = 3000, epsilon: float = 0.3, noise: float = 0.05, seed: int = 7
) -> SimulationResult:
    rng = np.random.default_rng(seed)
    contexts = [sample_context(rng) for _ in range(n)]
    X = np.array([featurize(c) for c in contexts])
    arms, props, rewards = [], [], []
    for c in contexts:  # logging policy: ε-uniform around the deterministic baseline
        base = _baseline_index(c)
        p = np.full(len(ARMS), epsilon / len(ARMS))
        p[base] += 1 - epsilon
        a = int(rng.choice(len(ARMS), p=p))
        arms.append(a)
        props.append(p[a])
        rewards.append(true_reward(c, a) + rng.normal(0, noise))
    logged = Logged(
        X=X, arms=np.array(arms), propensities=np.array(props), rewards=np.array(rewards)
    )

    half = n // 2  # train on first half, evaluate on held-out second half
    train = Logged(X[:half], logged.arms[:half], logged.propensities[:half], logged.rewards[:half])
    test = Logged(X[half:], logged.arms[half:], logged.propensities[half:], logged.rewards[half:])
    test_ctx = contexts[half:]

    policies: dict[str, Policy] = {
        "epsilon_greedy": EpsilonGreedy(epsilon=0.0),
        "linucb": LinUCB(epsilon=0.0, alpha=0.0),
        "lints": LinTS(epsilon=0.0, seed=seed),
    }
    for pol_ in policies.values():
        for x, a, prop, r in zip(
            train.X, train.arms, train.propensities, train.rewards, strict=True
        ):
            pol_.update(x, ARMS[int(a)].value, float(r), weight=1.0 / prop)

    def value_of(choose: Any) -> float:
        return float(np.mean([true_reward(c, choose(featurize(c), c)) for c in test_ctx]))

    true_values = {"baseline": value_of(lambda _x, c: _baseline_index(c))}
    ope: dict[str, dict[str, dict[str, float]]] = {}
    share: dict[str, dict[str, float]] = {}
    base_target = deterministic_target(baseline_from_x)
    ope["baseline"] = {k: asdict(v) for k, v in evaluate(test, base_target, seed=seed).items()}
    for name, pol in policies.items():

        def greedy(x: np.ndarray, _c: Any = None, pol: Policy = pol) -> int:
            return int(np.argmax(pol.predict(x)))

        true_values[name] = value_of(greedy)
        est = evaluate(test, deterministic_target(greedy), seed=seed)
        ope[name] = {k: asdict(v) for k, v in est.items()}
        picks = np.bincount([greedy(featurize(c)) for c in test_ctx], minlength=len(ARMS))
        share[name] = {
            ARMS[i].value: round(float(picks[i] / len(test_ctx)), 3) for i in range(len(ARMS))
        }
    return SimulationResult(
        n_logged=n,
        epsilon_logging=epsilon,
        true_values={k: round(v, 5) for k, v in true_values.items()},
        ope={
            k: {
                e: {m: round(float(x), 5) if isinstance(x, float) else x for m, x in d.items()}
                for e, d in v.items()
            }
            for k, v in ope.items()
        },
        arm_share=share,
    )


def run_online(
    algorithm: str, steps: int = 2000, noise: float = 0.05, seed: int = 11
) -> dict[str, Any]:
    """Online learning in the simulator: cumulative regret against the oracle arm.

    This is where the algorithms differ (exploration strategy); offline they share
    the same ridge estimator and converge to the same greedy policy.
    """
    from agenthive.routing.bandits import ALGORITHMS

    rng = np.random.default_rng(seed)
    params: dict[str, Any] = (
        {"epsilon": 0.1}
        if algorithm == "epsilon_greedy"
        else {"epsilon": 0.0, "alpha": 0.4}
        if algorithm == "linucb"
        else {"epsilon": 0.0, "seed": seed}
    )
    policy = ALGORITHMS[algorithm](**params)
    regret, curve = 0.0, []
    base_regret = 0.0
    for t in range(steps):
        ctx = sample_context(rng)
        x = featurize(ctx)
        arm, _p = policy.choose(x, rng)
        a = ARMS.index(arm)
        truths = [true_reward(ctx, i) for i in range(len(ARMS))]
        regret += max(truths) - truths[a]
        base_regret += max(truths) - truths[_baseline_index(ctx)]
        policy.update(x, arm.value, truths[a] + rng.normal(0, noise))
        if (t + 1) % max(1, steps // 20) == 0:
            curve.append(
                {
                    "step": t + 1,
                    "regret": round(regret, 4),
                    "baseline_regret": round(base_regret, 4),
                }
            )
    return {
        "mode": "simulation",
        "algorithm": algorithm,
        "steps": steps,
        "cumulative_regret": round(regret, 4),
        "baseline_regret": round(base_regret, 4),
        "curve": curve,
    }
