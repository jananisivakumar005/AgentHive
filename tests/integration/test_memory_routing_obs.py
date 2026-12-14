"""Memory, routing (reward + service + CLI), output guard, PDF, insights API."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from agenthive.api.container import Container
from agenthive.config import Settings
from agenthive.db.models import (
    Execution,
    Feedback,
    MemoryItem,
    RoutingDecision,
    Subtask,
    User,
)
from agenthive.domain.contracts import ReportDraft
from agenthive.domain.enums import AgentName, ExecutionStatus, Role, SubtaskStatus
from agenthive.guardrails.output import scrub
from agenthive.memory.service import MemoryService
from agenthive.reporting.assembler import assemble
from agenthive.reporting.render import render_pdf, to_html
from agenthive.routing.bandits import LinTS, featurize, policy_from_dict
from agenthive.routing.reward import RewardInputs, compute_reward
from agenthive.routing.service import RoutingService
from agenthive.routing.simulator import run_online, run_simulation
from agenthive.security.passwords import hash_password
from tests.integration.helpers import INTEGRATION, bearer, login, make_user

pytestmark = INTEGRATION


async def _user(session: AsyncSession, email: str = "m@x.io") -> User:
    u = User(email=email, password_hash=hash_password("x"), role=Role.ANALYST)
    session.add(u)
    await session.commit()
    return u


async def _exe(session: AsyncSession, user: User, **kw: object) -> Execution:
    e = Execution(user_id=user.id, objective="Compare North revenue in Q2 and Q3", **kw)
    session.add(e)
    await session.commit()
    return e


# ------------------------------------------------------------------- memory


@pytest.fixture
async def memory(settings: Settings, container: Container, tmp_path: Path) -> MemoryService:
    s = settings.model_copy(update={"qdrant_path": tmp_path / "qdrant"})
    m = MemoryService.from_settings(s, container.sessionmaker)
    yield m
    await m.qdrant.close()


async def test_memory_remember_recall_isolation_and_deletion(
    memory: MemoryService, session: AsyncSession
) -> None:
    alice, bob = await _user(session, "a@x.io"), await _user(session, "b@x.io")
    e = await _exe(session, alice)
    report = "# R\n\n## Executive summary\n\nNorth revenue fell after a distributor exit.\n"
    item = await memory.remember_execution(alice.id, e.id, "Why did North revenue fall?", report)
    assert item is not None
    assert (
        await memory.remember_execution(alice.id, e.id, "Why did North revenue fall?", report)
        is None
    )  # dedup
    hits = await memory.recall(alice.id, "north revenue decline distributor")
    assert hits and "distributor" in hits[0]
    assert await memory.recall(bob.id, "north revenue decline distributor") == []  # isolation
    assert await memory.delete(alice.id) == 1
    assert await memory.recall(alice.id, "north revenue decline distributor") == []


async def test_memory_redacts_pii_and_skips_high_risk(
    memory: MemoryService, session: AsyncSession
) -> None:
    u = await _user(session)
    e = await _exe(session, u)
    await memory.remember_execution(u.id, e.id, "Orders for jane@corp.example", "")
    items = await memory.list_items(u.id)
    assert items and "jane@corp.example" not in items[0]["text"] and "[EMAIL]" in items[0]["text"]
    e2 = await _exe(session, u)
    assert await memory.remember_execution(u.id, e2.id, "card 4111 1111 1111 1111", "") is None


async def test_memory_expiry_sweep(memory: MemoryService, session: AsyncSession) -> None:
    u = await _user(session)
    e = await _exe(session, u)
    await memory.remember_execution(u.id, e.id, "Quarterly revenue analysis", "")
    await session.execute(
        sa.update(MemoryItem).values(expires_at=datetime.now(UTC) - timedelta(days=1))
    )
    await session.commit()
    assert await memory.sweep_expired() == 1


async def test_session_short_term_memory(memory: MemoryService, session: AsyncSession) -> None:
    u = await _user(session)
    sid = uuid.uuid4()
    await memory.add_session_message(u.id, sid, "user", "Revenue for North?")
    await memory.add_session_message(u.id, sid, "assistant", "succeeded: North review")
    assert await memory.recent_session(u.id, sid) == [
        "user: Revenue for North?",
        "assistant: succeeded: North review",
    ]


# ------------------------------------------------------------------ routing


def test_reward_excludes_llm_scores_and_penalises() -> None:
    good, _ = compute_reward(RewardInputs(True, 1.0, "eval", 30, 300, 0.01, 1.0))
    slow, _ = compute_reward(RewardInputs(True, 1.0, "eval", 600, 300, 0.01, 1.0))
    blocked, comps = compute_reward(
        RewardInputs(True, 1.0, "eval", 30, 300, 0.01, 1.0, guardrail_blocks=3)
    )
    assert good > slow > -1 and blocked < good and comps["quality_source"] == "eval"
    assert set(RewardInputs.__dataclass_fields__) >= {"quality", "quality_source"}


def test_policy_serialisation_roundtrip_and_propensities() -> None:
    p = LinTS(epsilon=0.05, seed=3)
    x = featurize({"task_category": "research", "complexity": "high", "n_subtasks": 4})
    p.update(x, "thorough", 0.9)
    q = policy_from_dict(p.to_dict())
    probs = q.probabilities(x)
    assert np.isclose(probs.sum(), 1) and (probs > 0).all()
    assert np.allclose(probs, p.probabilities(x))  # reproducible across instances


def test_simulation_policies_beat_baseline_and_ope_tracks_truth() -> None:
    r = run_simulation(n=1500, seed=5).to_dict()
    tv = r["true_values"]
    assert tv["lints"] >= tv["baseline"]
    assert abs(r["ope"]["lints"]["dr"]["value"] - tv["lints"]) < 0.02
    online = run_online("lints", steps=600)
    assert online["cumulative_regret"] < online["baseline_regret"]


async def test_routing_service_logs_decision_and_reward(
    settings: Settings, container: Container, session: AsyncSession
) -> None:
    u = await _user(session)
    e = await _exe(
        session,
        u,
        started_at=datetime.now(UTC) - timedelta(seconds=40),
        completed_at=datetime.now(UTC),
        status=ExecutionStatus.SUCCEEDED,
    )
    session.add(
        Subtask(
            execution_id=e.id,
            key="t1",
            agent=AgentName.DATABASE,
            description="q",
            status=SubtaskStatus.SUCCEEDED,
        )
    )
    await session.commit()
    svc = RoutingService(
        settings.model_copy(update={"routing_explore_epsilon": 0.3}),
        container.sessionmaker,
        None,
        None,
        explore_epsilon=0.3,
        seed=1,
    )
    d = await svc.choose(
        e.id, {"task_category": "business_analytics", "complexity": "low", "n_subtasks": 1}
    )
    assert 0 < d.propensity <= 1 and d.mode == "baseline"
    r1 = await svc.record_outcome(e.id)
    session.add(Feedback(execution_id=e.id, user_id=u.id, rating=1))
    await session.commit()
    r2 = await svc.record_outcome(e.id)  # human feedback now overrides the proxy
    row = await session.scalar(
        sa.select(RoutingDecision).where(RoutingDecision.execution_id == e.id)
    )
    await session.refresh(row)
    assert r1 is not None and r2 is not None and r2 < r1
    assert row is not None and row.reward_components["quality_source"] == "feedback"


# ---------------------------------------------------------- output + report


def test_output_scrub_removes_secrets_and_pii() -> None:
    text, found = scrub("key AKIAABCDEFGHIJKLMNOP and mail a@b.io and postgres://u:pw@h/db")
    assert "AKIA" not in text and "a@b.io" not in text and "pw@" not in text
    assert {"aws_access_key", "pii_email", "connection_string"} <= set(found)


def test_pdf_render_escapes_html_and_blocks_external_resources(tmp_path: Path) -> None:
    draft = ReportDraft(
        title="T",
        executive_summary="<script>alert(1)</script> <img src='http://evil.example/x.png'>",
        sections=[{"heading": "H", "body": "| a | b |\n|---|---|\n| 1 | 2 |"}],
    )
    rep = assemble(
        draft, payloads={}, sources={}, allow=set(), methodology=["m"], extra_limitations=[]
    )
    html = to_html(rep)
    assert "<script>" not in html and "<img" not in html and "<table>" in html
    pdf = render_pdf(rep, tmp_path / "r.pdf")
    assert pdf.read_bytes().startswith(b"%PDF")


# ------------------------------------------------------------- insights API


async def test_metrics_and_routing_endpoints_admin_only(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "admin@x.io", Role.ADMIN)
    await make_user(session, "ana@x.io", Role.ANALYST)
    admin, ana = await login(client, "admin@x.io"), await login(client, "ana@x.io")
    for path in (
        "/api/v1/metrics",
        "/api/v1/routing/performance",
        "/api/v1/evaluations",
        "/api/v1/jobs/dead-letter",
    ):
        assert (await client.get(path, headers=bearer(ana))).status_code == 403, path
        assert (await client.get(path, headers=bearer(admin))).status_code == 200, path
    m = (await client.get("/api/v1/metrics", headers=bearer(admin))).json()
    assert m["executions"]["total"] == 0 and m["estimated_cost_usd"] == 0  # real, not seeded


async def test_erase_my_data(
    client: AsyncClient, session: AsyncSession, settings: Settings
) -> None:
    await make_user(session, "ana@x.io", Role.ANALYST)
    tok = await login(client, "ana@x.io")
    created = await client.post(
        "/api/v1/tasks",
        headers=bearer(tok),
        json={"objective": "Compare revenue by region for 2025 please"},
    )
    eid = created.json()["task_id"]
    report_dir = settings.artifact_root / eid
    chart_dir = settings.artifact_root / "charts" / eid
    for d in (report_dir, chart_dir):
        d.mkdir(parents=True, exist_ok=True)
        (d / "artefact.txt").write_text("x")
    assert (await client.delete("/api/v1/me/data", headers=bearer(tok))).status_code == 204
    assert await session.scalar(sa.select(sa.func.count()).select_from(Execution)) == 0
    assert not report_dir.exists() and not chart_dir.exists()
    assert settings.artifact_root.exists()  # only this user's folders were removed
