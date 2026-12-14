"""Evaluation CLI.

    agenthive-eval build                       # (re)compute ground truth + fixtures
    agenthive-eval run --suite security        # deterministic, no LLM (CI)
    agenthive-eval run --suite agents --mode live|record|replay
    agenthive-eval run --suite all --mode replay

Results go to ``eval/reports/<run_id>.json|.md`` and the ``eval_runs`` /
``eval_results`` tables. Nothing is written for cases that did not run.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess  # nosec B404 - only used for a fixed git rev-parse
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agenthive.config import Settings, get_settings
from agenthive.db.models import EvalResult, EvalRun, User
from agenthive.db.session import create_engine, create_sessionmaker
from agenthive.domain.enums import Role
from agenthive.evaluation import dataset as ds
from agenthive.evaluation.runner import (
    AgentCaseResult,
    CassetteProvider,
    aggregate_agents,
    new_run_id,
    run_agent_case,
    run_deterministic,
    security_summary,
)
from agenthive.jobs.queue import JobQueue
from agenthive.jobs.runner import ExecutionRunner
from agenthive.jobs.worker import Worker, checkpoint_dsn
from agenthive.llm.client import LLMClient, build_llm_client
from agenthive.security.passwords import hash_password

DATASET = Path("eval/datasets/benchmark_v1.jsonl")
FIXTURES = Path("eval/fixtures/files")
CASSETTES = Path("eval/cassettes")
REPORTS = Path("eval/reports")


@dataclass
class EvalEnvironment:
    settings: Settings
    sessionmaker: async_sessionmaker[AsyncSession]
    redis: Redis
    worker: Worker
    fixtures: Path

    async def eval_user(self, s: AsyncSession) -> User:
        user = await s.scalar(sa.select(User).where(User.email == "eval-bot@agenthive.local"))
        if user is None:
            import secrets

            user = User(
                email="eval-bot@agenthive.local",
                password_hash=hash_password(secrets.token_urlsafe(24)),
                role=Role.ANALYST,
                daily_cost_limit_usd=1000,
            )
            s.add(user)
            await s.commit()
        return user


def _git_sha() -> str | None:
    try:
        return (
            subprocess.run(  # nosec B603, B607
                ["git", "rev-parse", "HEAD"],  # noqa: S607 - fixed argv: git rev-parse
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            ).stdout.strip()
            or None
        )
    except OSError:
        return None


def _markdown(summary: dict[str, Any]) -> str:
    lines = [
        f"# Evaluation run {summary['run_id']}",
        "",
        f"- Date: {summary['date']}",
        f"- Dataset: {summary['dataset_version']}",
        f"- Mode: {summary['mode']}",
        f"- Git: {summary.get('git_sha')}",
        "",
    ]
    for section in ("security", "agents"):
        if section in summary:
            lines += [f"## {section.title()}", "", "| Metric | Value |", "|---|---|"]
            lines += [f"| {k} | {v} |" for k, v in summary[section].items()]
            lines.append("")
    if summary.get("failures"):
        lines += ["## Failing cases", ""] + [f"- {f}" for f in summary["failures"]]
    return "\n".join(lines) + "\n"


async def run(suite: str, mode: str, case_filter: str | None, persist: bool) -> dict[str, Any]:
    settings = get_settings()
    cases = ds.load(DATASET)
    if case_filter:
        cases = [c for c in cases if c.id.startswith(case_filter)]
    run_id = new_run_id()
    summary: dict[str, Any] = {
        "run_id": run_id,
        "date": datetime.now(UTC).isoformat(),
        "dataset_version": ds.DATASET_VERSION,
        "mode": mode,
        "git_sha": _git_sha(),
        "failures": [],
    }
    all_results: list[dict[str, Any]] = []

    if suite in ("security", "all"):
        sec_cases = [c for c in cases if c.kind != "agent"]
        allowed = frozenset(settings.bizdata_allowed_schemas)
        res = [run_deterministic(c, allowed) for c in sec_cases]
        summary["security"] = security_summary(res, sec_cases)
        summary["failures"] += [
            f"{r['case_id']}: got {r['outcome']}" for r in res if not r["passed"]
        ]
        all_results += [
            {
                "case_id": r["case_id"],
                "metrics": r["metrics"] | {"outcome": r["outcome"]},
                "passed": r["passed"],
                "execution_id": None,
            }
            for r in res
        ]

    if suite in ("agents", "all"):
        agent_cases = [c for c in cases if c.kind == "agent"]
        engine = create_engine(settings)
        sm = create_sessionmaker(engine)
        redis = Redis.from_url(settings.redis_url.get_secret_value())
        base = build_llm_client(settings)
        inner = base.providers[0] if base.providers else None
        if mode != "replay" and inner is None:
            raise SystemExit(
                "live/record mode needs a configured LLM provider (set GEMINI_API_KEY)"
            )
        results: list[AgentCaseResult] = []
        async with AsyncPostgresSaver.from_conn_string(checkpoint_dsn(settings)) as saver:
            await saver.setup()
            from agenthive.wiring import build_runtime_services

            services = await build_runtime_services(settings, sm, redis)
            for case in agent_cases:
                provider = CassetteProvider(inner, CASSETTES / case.id, mode)
                runner = ExecutionRunner(
                    settings=settings,
                    sessionmaker=sm,
                    redis=redis,
                    llm=LLMClient([provider], prices=base.prices),
                    tools=services.tools,
                    checkpointer=saver,
                    memory=None,
                    routing=services.routing,
                    output_guard=services.output_guard,
                )
                env = EvalEnvironment(
                    settings, sm, redis, Worker(runner, JobQueue(sm), settings), FIXTURES
                )
                r = await run_agent_case(case, env)
                if mode != "replay" and r.execution_id and r.skipped_reason is None:
                    r.metrics |= await _deepeval(settings, sm, r.execution_id, case.objective)
                results.append(r)
                sys.stdout.write(
                    f"{case.id}: {r.status} score={r.metrics.get('score')} "
                    f"{r.skipped_reason or ''}\n"
                )
        summary["agents"] = aggregate_agents(results)
        summary["failures"] += [
            f"{r.case_id}: {r.status} {r.metrics}"
            for r in results
            if not r.passed and r.skipped_reason is None
        ]
        all_results += [
            {
                "case_id": r.case_id,
                "metrics": r.metrics,
                "passed": r.passed,
                "execution_id": r.execution_id,
                "skipped": r.skipped_reason,
            }
            for r in results
        ]
        await redis.aclose()
        await engine.dispose()

    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / f"{run_id}.json").write_text(
        json.dumps({"summary": summary, "results": all_results}, indent=2, default=str),
        encoding="utf-8",
    )
    (REPORTS / f"{run_id}.md").write_text(_markdown(summary), encoding="utf-8")
    if persist:
        await _persist(settings, summary, all_results, mode)
    return summary


async def _deepeval(
    settings: Settings, sm: async_sessionmaker[AsyncSession], execution_id: str, objective: str
) -> dict[str, Any]:
    """Secondary, LLM-judged metrics via DeepEval (live/record only; optional extra)."""
    import uuid
    from pathlib import Path as _Path

    from agenthive.db.models import Evidence, Execution, Report

    try:
        from agenthive.evaluation.deepeval_adapter import judge_report
    except ImportError:
        return {"deepeval_note": "not installed (uv sync --extra eval)"}
    async with sm() as s:
        eid = uuid.UUID(execution_id)
        rep = await s.scalar(sa.select(Report).where(Report.execution_id == eid))
        exe = await s.get(Execution, eid)
        evidence = [
            json.dumps(e.payload, default=str)
            for e in await s.scalars(sa.select(Evidence).where(Evidence.execution_id == eid))
        ]
    if rep is None or exe is None:
        return {}
    try:
        return await judge_report(
            build_llm_client(settings),
            objective=objective,
            report_md=_Path(rep.md_path).read_text(encoding="utf-8"),
            evidence_texts=evidence,
            plan=exe.plan,
        )
    except Exception as exc:
        return {"deepeval_error": type(exc).__name__}


async def _persist(
    settings: Settings, summary: dict[str, Any], results: list[dict[str, Any]], mode: str
) -> None:
    import uuid

    engine = create_engine(settings)
    async with create_sessionmaker(engine)() as s:
        run_row = EvalRun(
            dataset_version=ds.DATASET_VERSION,
            mode=mode,
            git_sha=summary.get("git_sha"),
            models={
                "providers": settings.llm_providers,
                "fast": settings.gemini_model_fast,
                "strong": settings.gemini_model_strong,
            },
            summary={k: v for k, v in summary.items() if k != "failures"},
        )
        s.add(run_row)
        await s.flush()
        for r in results:
            if r.get("skipped"):
                continue
            s.add(
                EvalResult(
                    eval_run_id=run_row.id,
                    case_id=r["case_id"],
                    execution_id=uuid.UUID(r["execution_id"]) if r.get("execution_id") else None,
                    metrics=r["metrics"],
                    passed=bool(r["passed"]),
                )
            )
        await s.commit()
    await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="agenthive-eval")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    r = sub.add_parser("run")
    r.add_argument("--suite", choices=["security", "agents", "all"], default="security")
    r.add_argument("--mode", choices=["live", "record", "replay"], default="replay")
    r.add_argument("--cases", default=None, help="case id prefix filter, e.g. BA- or SEC-SQL")
    r.add_argument("--no-persist", action="store_true")
    args = p.parse_args(argv)
    if args.cmd == "build":
        settings = get_settings()
        url = settings.bizdata_url or settings.bizdata_admin_url
        if url is None:
            raise SystemExit("set BIZDATA_URL (read-only is enough) to compute ground truth")
        cases = asyncio.run(ds.build(url.get_secret_value(), DATASET, FIXTURES))
        kinds: dict[str, int] = {}
        for c in cases:
            kinds[c.kind] = kinds.get(c.kind, 0) + 1
        sys.stdout.write(json.dumps({"cases": len(cases), "by_kind": kinds}) + "\n")
        return 0
    summary = asyncio.run(run(args.suite, args.mode, args.cases, not args.no_persist))
    sys.stdout.write(_markdown(summary))
    return 0 if not summary["failures"] else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["EvalEnvironment", "asdict"]
