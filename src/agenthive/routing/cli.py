"""Routing policy lifecycle CLI (blueprint §13.6).

    agenthive-routing simulate  [--out data/routing/simulation.json]
    agenthive-routing export    --out data/routing/dataset.jsonl
    agenthive-routing train     --dataset data/routing/dataset.jsonl --algorithm lints
    agenthive-routing activate  --version <v> [--force]

``train`` evaluates the new policy against the deterministic baseline with
off-policy estimators on a held-out split and stores the report with the
policy version. ``activate`` refuses a policy whose DR lower bound does not
beat the baseline (unless ``--force``).
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import subprocess  # nosec B404 - only used for a fixed git rev-parse
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import sqlalchemy as sa

from agenthive.config import get_settings
from agenthive.db.models import RoutingDecision, RoutingPolicy
from agenthive.db.session import create_engine, create_sessionmaker
from agenthive.routing.bandits import ALGORITHMS, ARMS, baseline_from_x, featurize
from agenthive.routing.ope import Logged, deterministic_target, evaluate
from agenthive.routing.reward import REWARD_VERSION, compute_reward
from agenthive.routing.service import reward_inputs
from agenthive.routing.simulator import run_online, run_simulation

MIN_SAMPLES = 50


def _git_sha() -> str | None:
    try:
        out = subprocess.run(  # nosec B603, B607
            ["git", "rev-parse", "HEAD"],  # noqa: S607 - fixed argv: git rev-parse
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return out.stdout.strip() or None
    except OSError:
        return None


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")


async def export(out: Path) -> dict[str, Any]:
    settings = get_settings()
    engine = create_engine(settings)
    sm = create_sessionmaker(engine)
    rows = []
    async with sm() as s:
        decisions = list(
            await s.scalars(sa.select(RoutingDecision).order_by(RoutingDecision.created_at))
        )
        for d in decisions:
            inputs = await reward_inputs(s, d.execution_id, settings)
            if inputs is None:
                continue
            reward, comps = compute_reward(inputs)  # recomputed: includes later feedback
            rows.append(
                {
                    "execution_id": str(d.execution_id),
                    "context": d.context,
                    "arm": d.arm,
                    "propensity": d.propensity,
                    "mode": d.mode,
                    "reward": reward,
                    "components": comps,
                }
            )
    await engine.dispose()
    body = "\n".join(json.dumps(r, sort_keys=True) for r in rows)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(body, encoding="utf-8")
    meta = {
        "rows": len(rows),
        "sha256": hashlib.sha256(body.encode()).hexdigest(),
        "reward_version": REWARD_VERSION,
    }
    _write(out.with_suffix(".meta.json"), meta)
    return meta


def _load(path: Path) -> Logged:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return Logged(
        X=np.array([featurize(r["context"]) for r in rows]),
        arms=np.array([[a.value for a in ARMS].index(r["arm"]) for r in rows]),
        propensities=np.array([r["propensity"] for r in rows]),
        rewards=np.array([r["reward"] for r in rows]),
    )


async def train(dataset: Path, algorithm: str, out_dir: Path, seed: int) -> dict[str, Any]:
    logged = _load(dataset)
    n = len(logged.rewards)
    if n < MIN_SAMPLES:
        raise SystemExit(
            f"need at least {MIN_SAMPLES} logged decisions with rewards, have {n}. "
            "Use `simulate` meanwhile, or collect data with "
            "ROUTING_EXPLORE_EPSILON > 0."
        )
    if np.allclose(logged.propensities, 1.0):
        raise SystemExit(
            "all logged propensities are 1.0 (pure baseline): off-policy "
            "evaluation of other arms is impossible. Collect data with "
            "ROUTING_EXPLORE_EPSILON > 0."
        )
    split = int(n * 0.7)
    policy = ALGORITHMS[algorithm](epsilon=0.05, seed=seed)
    for i in range(split):
        policy.update(
            logged.X[i],
            ARMS[int(logged.arms[i])].value,
            float(logged.rewards[i]),
            weight=1.0 / float(logged.propensities[i]),
        )
    test = Logged(
        logged.X[split:], logged.arms[split:], logged.propensities[split:], logged.rewards[split:]
    )
    est_policy = evaluate(test, policy.probabilities, seed=seed)
    est_base = evaluate(test, deterministic_target(baseline_from_x), seed=seed)
    dataset_hash = hashlib.sha256(dataset.read_bytes()).hexdigest()
    version = f"{algorithm}-{datetime.now(UTC):%Y%m%d%H%M%S}-{dataset_hash[:8]}"
    report = {
        "policy": {k: _est(v) for k, v in est_policy.items()},
        "baseline": {k: _est(v) for k, v in est_base.items()},
        "train_n": split,
        "test_n": n - split,
    }
    record = {
        "version": version,
        "algorithm": algorithm,
        "dataset_sha256": dataset_hash,
        "git_sha": _git_sha(),
        "reward_version": REWARD_VERSION,
        "ope": report,
        "policy": policy.to_dict(),
    }
    _write(out_dir / f"{version}.json", record)
    settings = get_settings()
    engine = create_engine(settings)
    async with create_sessionmaker(engine)() as s:
        s.add(
            RoutingPolicy(
                version=version,
                algorithm=algorithm,
                arms=[a.value for a in ARMS],
                params={"ope": report, "seed": seed},
                git_sha=record["git_sha"],
                dataset_hash=dataset_hash,
                active=False,
            )
        )
        await s.commit()
    await engine.dispose()
    return {"version": version, "ope": report}


def _est(v: Any) -> dict[str, float]:
    return {"value": v.value, "ci_low": v.ci_low, "ci_high": v.ci_high, "n": v.n}


async def activate(version: str, policy_dir: Path, force: bool) -> None:
    settings = get_settings()
    path = policy_dir / f"{version}.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    dr, base = record["ope"]["policy"]["dr"], record["ope"]["baseline"]["dr"]
    if dr["ci_low"] <= base["value"] and not force:
        raise SystemExit(
            f"refusing: DR lower bound {dr['ci_low']:.4f} does not beat baseline "
            f"{base['value']:.4f} (use --force to override)"
        )
    _write(settings.routing_policy_path, record)
    engine = create_engine(settings)
    async with create_sessionmaker(engine)() as s:
        await s.execute(sa.update(RoutingPolicy).values(active=False))
        await s.execute(
            sa.update(RoutingPolicy).where(RoutingPolicy.version == version).values(active=True)
        )
        await s.commit()
    await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="agenthive-routing")
    sub = p.add_subparsers(dest="cmd", required=True)
    sim = sub.add_parser("simulate")
    routing_dir = get_settings().routing_policy_path.parent.parent / "routing"
    policy_dir = get_settings().routing_policy_path.parent
    sim.add_argument("--out", type=Path, default=routing_dir / "simulation.json")
    sim.add_argument("--n", type=int, default=3000)
    ex = sub.add_parser("export")
    ex.add_argument("--out", type=Path, default=routing_dir / "dataset.jsonl")
    tr = sub.add_parser("train")
    tr.add_argument("--dataset", type=Path, default=routing_dir / "dataset.jsonl")
    tr.add_argument("--algorithm", choices=sorted(ALGORITHMS), default="lints")
    tr.add_argument("--out-dir", type=Path, default=policy_dir)
    tr.add_argument("--seed", type=int, default=0)
    ac = sub.add_parser("activate")
    ac.add_argument("--version", required=True)
    ac.add_argument("--policy-dir", type=Path, default=policy_dir)
    ac.add_argument("--force", action="store_true")
    args = p.parse_args(argv)

    if args.cmd == "simulate":
        result = run_simulation(n=args.n).to_dict()
        result["online"] = {a: run_online(a) for a in ALGORITHMS}
        _write(args.out, result)
        sys.stdout.write(
            json.dumps(
                {
                    "true_values": result["true_values"],
                    "online_regret": {
                        a: r["cumulative_regret"] for a, r in result["online"].items()
                    },
                },
                indent=2,
            )
            + "\n"
        )
    elif args.cmd == "export":
        sys.stdout.write(json.dumps(asyncio.run(export(args.out))) + "\n")
    elif args.cmd == "train":
        sys.stdout.write(
            json.dumps(
                asyncio.run(train(args.dataset, args.algorithm, args.out_dir, args.seed)),
                indent=2,
                default=str,
            )
            + "\n"
        )
    elif args.cmd == "activate":
        asyncio.run(activate(args.version, args.policy_dir, args.force))
        sys.stdout.write(f"activated {args.version}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
