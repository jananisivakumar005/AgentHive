"""Agent-engine workflow tests: real Postgres (records + LangGraph checkpoints) and
Redis, scripted LLM, fake tool layer. Each test drives the actual worker path."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
import sqlalchemy as sa
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from agenthive.api.container import Container
from agenthive.config import Settings
from agenthive.db.models import (
    AgentRun,
    Approval,
    Execution,
    GuardrailEvent,
    Job,
    LLMCall,
    Report,
    Subtask,
    ToolCall,
)
from agenthive.domain.enums import ApprovalStatus, JobKind
from agenthive.domain.errors import AppError, ErrorCode
from agenthive.execution.events import EventPublisher
from agenthive.execution.recorder import ExecutionRecorder
from agenthive.jobs.queue import JobQueue, enqueue
from agenthive.jobs.runner import ExecutionRunner, cancel_key
from agenthive.jobs.worker import Worker, checkpoint_dsn
from agenthive.llm.client import LLMClient
from agenthive.llm.providers import ScriptedProvider
from tests.integration.helpers import INTEGRATION
from tests.workflow.support import FakeGateway, Script, create_execution, db_plan

pytestmark = INTEGRATION


@pytest.fixture
async def saver(settings: Settings, container: Container) -> AsyncIterator[AsyncPostgresSaver]:
    async with AsyncPostgresSaver.from_conn_string(checkpoint_dsn(settings)) as s:
        await s.setup()
        yield s


@pytest.fixture
def wf_settings(settings: Settings, tmp_path: Any) -> Settings:
    return settings.model_copy(update={"artifact_root": tmp_path / "artifacts"})


def make_worker(
    wf_settings: Settings,
    container: Container,
    saver: AsyncPostgresSaver,
    script: Script,
    gateway: FakeGateway | None = None,
) -> tuple[Worker, ScriptedProvider, FakeGateway]:
    provider = ScriptedProvider(script)
    gw = gateway or FakeGateway(ExecutionRecorder(container.sessionmaker))
    runner = ExecutionRunner(
        settings=wf_settings,
        sessionmaker=container.sessionmaker,
        redis=container.redis,
        llm=LLMClient([provider], retry_attempts=1),
        tools=gw,
        checkpointer=saver,
    )
    return Worker(runner, JobQueue(container.sessionmaker), wf_settings), provider, gw


async def get(container: Container, model: Any, execution_id: uuid.UUID) -> list[Any]:
    async with container.sessionmaker() as s:
        return list(await s.scalars(sa.select(model).where(model.execution_id == execution_id)))


async def execution(container: Container, eid: uuid.UUID) -> Execution:
    async with container.sessionmaker() as s:
        exe = await s.get(Execution, eid)
        assert exe is not None
        return exe


async def test_happy_path_produces_evidence_locked_report(
    wf_settings: Settings, container: Container, saver: AsyncPostgresSaver
) -> None:
    eid = await create_execution(container.sessionmaker)
    worker, provider, gw = make_worker(wf_settings, container, saver, Script())
    assert await worker.process_one()

    exe = await execution(container, eid)
    assert exe.status.value == "succeeded", exe.final_result
    assert exe.plan and exe.task_category and exe.started_at and exe.completed_at
    assert exe.tokens_in > 0 and exe.final_result["arm"] == "economy"
    [report] = await get(container, Report, eid)
    md = open(report.md_path, encoding="utf-8").read()
    assert "498,926.00" in md and "872,857.00" in md  # resolved from evidence, not typed
    assert "[unverified]" not in md and "## Methodology" in md and "## Evidence" in md
    [sub] = await get(container, Subtask, eid)
    assert sub.status.value == "succeeded" and sub.attempts == 1
    runs = {r.agent.value for r in await get(container, AgentRun, eid)}
    assert runs == {"supervisor", "database", "critic", "report"}
    assert len(await get(container, ToolCall, eid)) == 1
    assert len(await get(container, LLMCall, eid)) == len(provider.calls)
    events = await EventPublisher(container.redis).read(eid, block_ms=1)
    types = [e["type"] for _, e in events]
    for t in (
        "plan",
        "routing",
        "subtask_started",
        "tool_call",
        "tool_result",
        "critic",
        "completed",
    ):
        assert t in types
    assert gw.calls == [
        ("database", "execute_readonly_query", {"sql": "SELECT quarter, revenue FROM q"})
    ]


async def test_hallucinated_number_is_caught_and_revised(
    wf_settings: Settings, container: Container, saver: AsyncPostgresSaver
) -> None:
    attempts = {"n": 0}

    def finding(eid: str) -> str:
        attempts["n"] += 1
        return "Q3 revenue was 612,000." if attempts["n"] == 1 else "Q3 revenue was 498,926."

    eid = await create_execution(container.sessionmaker)
    worker, _, _ = make_worker(wf_settings, container, saver, Script(finding=finding))
    await worker.process_one()
    exe = await execution(container, eid)
    assert exe.status.value == "succeeded"
    [sub] = await get(container, Subtask, eid)
    assert sub.attempts == 2  # first attempt rejected by the numeric check


async def test_unsupported_number_without_revisions_fails_required_subtask(
    wf_settings: Settings, container: Container, saver: AsyncPostgresSaver
) -> None:
    eid = await create_execution(container.sessionmaker)
    script = Script(finding=lambda e: "Q3 revenue was 1,234,567.")
    worker, _, _ = make_worker(wf_settings, container, saver, script)
    await worker.process_one()
    exe = await execution(container, eid)
    assert exe.status.value == "failed"  # no approved subtask => no report
    assert exe.final_result["subtasks"] == {"t1": "failed"}
    assert not await get(container, Report, eid)


async def test_report_prose_numbers_are_replaced_when_unverifiable(
    wf_settings: Settings, container: Container, saver: AsyncPostgresSaver
) -> None:
    eid = await create_execution(container.sessionmaker)
    script = Script(report_body=lambda e: f"Revenue fell by 377,931 [{e}].")
    worker, _, _ = make_worker(wf_settings, container, saver, script)
    await worker.process_one()
    exe = await execution(container, eid)
    assert exe.status.value == "partial"
    assert any("377,931" in v for v in exe.final_result["violations"])
    [report] = await get(container, Report, eid)
    md = open(report.md_path, encoding="utf-8").read()
    assert "377,931" not in md and "[unverified]" in md


async def test_forbidden_tool_is_blocked_and_logged(
    wf_settings: Settings, container: Container, saver: AsyncPostgresSaver
) -> None:
    def misbehave(req: Any, n: int) -> dict[str, Any] | None:
        if n == 0:
            return {"action": "call_tool", "tool": "search_web", "arguments": {"query": "x"}}
        return None

    eid = await create_execution(container.sessionmaker)
    worker, _, gw = make_worker(wf_settings, container, saver, Script(on_specialist=misbehave))
    await worker.process_one()
    assert all(tool != "search_web" for _, tool, _ in gw.calls)
    events = await get(container, GuardrailEvent, eid)
    assert any(e.rule == "tool_not_allowed" for e in events)
    assert (await execution(container, eid)).status.value == "succeeded"


async def test_repeated_identical_tool_calls_trigger_loop_detection(
    wf_settings: Settings, container: Container, saver: AsyncPostgresSaver
) -> None:
    def loop(req: Any, n: int) -> dict[str, Any]:
        return {
            "action": "call_tool",
            "tool": "execute_readonly_query",
            "arguments": {"sql": "SELECT 1"},
        }

    eid = await create_execution(container.sessionmaker)
    worker, _, gw = make_worker(wf_settings, container, saver, Script(on_specialist=loop))
    await worker.process_one()
    assert len(gw.calls) == 1  # repeats served from cache, then halted
    rules = [e.rule for e in await get(container, GuardrailEvent, eid)]
    assert "loop_detected" in rules
    assert (await execution(container, eid)).status.value == "failed"


async def test_invalid_plan_gets_one_replan(
    wf_settings: Settings, container: Container, saver: AsyncPostgresSaver
) -> None:
    bad = db_plan(
        subtasks=[
            {
                "id": "t1",
                "description": "Analyse uploaded spreadsheet",
                "agent": "data_analyst",
                "depends_on": [],
                "expected_output": "stats",
            }
        ]
    )
    plans = [bad, db_plan()]

    class S(Script):
        def __call__(self, req: Any) -> Any:
            from agenthive.domain.contracts import Plan

            if req.response_model is Plan:
                return plans.pop(0)
            return super().__call__(req)

    eid = await create_execution(container.sessionmaker)
    worker, _, _ = make_worker(wf_settings, container, saver, S())
    await worker.process_one()
    assert (await execution(container, eid)).status.value == "succeeded"
    assert not plans


async def test_budget_exhaustion_stops_execution(
    wf_settings: Settings, container: Container, saver: AsyncPostgresSaver
) -> None:
    eid = await create_execution(container.sessionmaker, budget={"max_tokens": 1000})
    worker, _, _ = make_worker(wf_settings, container, saver, Script())
    await worker.process_one()
    exe = await execution(container, eid)
    assert exe.status.value in ("failed", "partial")
    assert any(e["code"] == "BUDGET_EXCEEDED" for e in exe.final_result["errors"])


async def test_cancellation(
    wf_settings: Settings, container: Container, saver: AsyncPostgresSaver
) -> None:
    eid = await create_execution(container.sessionmaker)
    await container.redis.set(cancel_key(eid), "1")
    worker, provider, _ = make_worker(wf_settings, container, saver, Script())
    await worker.process_one()
    exe = await execution(container, eid)
    assert exe.status.value == "cancelled"
    assert not provider.calls  # stopped before planning


async def test_crash_resumes_from_checkpoint_without_replanning(
    wf_settings: Settings, container: Container, saver: AsyncPostgresSaver
) -> None:
    crash = {"armed": True}

    def flaky(req: Any, n: int) -> dict[str, Any] | None:
        if crash["armed"]:
            crash["armed"] = False
            raise RuntimeError("worker died mid-subtask")
        return None

    script = Script(on_specialist=flaky)
    eid = await create_execution(container.sessionmaker)
    worker, _, _ = make_worker(wf_settings, container, saver, script)
    await worker.process_one()  # crashes -> job re-queued with backoff
    async with container.sessionmaker() as s:
        await s.execute(sa.update(Job).values(run_after=sa.func.now()))
        await s.commit()
    await worker.process_one()  # resumes from checkpoint
    assert (await execution(container, eid)).status.value == "succeeded"
    assert script.counts["supervisor"] == 1  # plan was not regenerated


async def test_provider_failure_is_classified_and_job_marked(
    wf_settings: Settings, container: Container, saver: AsyncPostgresSaver
) -> None:
    script = Script(supervisor_error=AppError(ErrorCode.FORBIDDEN, "bad key"))
    eid = await create_execution(container.sessionmaker)
    worker, _, _ = make_worker(wf_settings, container, saver, script)
    await worker.process_one()
    exe = await execution(container, eid)
    assert exe.status.value == "failed"
    assert exe.error and exe.error["code"] == "FORBIDDEN"


async def test_human_approval_pause_and_resume(
    wf_settings: Settings, container: Container, saver: AsyncPostgresSaver
) -> None:
    deliver = {"deliver_to": {"channel": "email", "recipient": "cfo@example.com"}}
    eid = await create_execution(container.sessionmaker, options=deliver)
    worker, _, gw = make_worker(wf_settings, container, saver, Script())
    await worker.process_one()
    exe = await execution(container, eid)
    assert exe.status.value == "awaiting_approval"
    assert not any(t == "create_notification" for _, t, _ in gw.calls)
    [approval] = await get(container, Approval, eid)

    # A resume without an approved DB record must not deliver.
    async with container.sessionmaker() as s:
        enqueue(s, eid, JobKind.RESUME, {"approval_id": str(approval.id), "decision": "approve"})
        await s.commit()
    async with container.sessionmaker() as s:
        await s.execute(sa.update(Approval).values(status=ApprovalStatus.DENIED))
        await s.commit()
    await worker.process_one()
    exe = await execution(container, eid)
    assert exe.status.value == "succeeded"
    assert exe.final_result["approval"]["status"] == "denied"
    assert not any(t == "create_notification" for _, t, _ in gw.calls)


async def test_human_approval_approved_delivers_once(
    wf_settings: Settings, container: Container, saver: AsyncPostgresSaver
) -> None:
    deliver = {"deliver_to": {"channel": "email", "recipient": "cfo@example.com"}}
    eid = await create_execution(container.sessionmaker, options=deliver)
    worker, _, gw = make_worker(wf_settings, container, saver, Script())
    await worker.process_one()
    [approval] = await get(container, Approval, eid)
    async with container.sessionmaker() as s:
        await s.execute(sa.update(Approval).values(status=ApprovalStatus.APPROVED))
        enqueue(s, eid, JobKind.RESUME, {"approval_id": str(approval.id)})
        await s.commit()
    await worker.process_one()
    exe = await execution(container, eid)
    assert exe.status.value == "succeeded"
    sends = [a for _, t, a in gw.calls if t == "create_notification"]
    assert len(sends) == 1 and sends[0]["approval_id"] == str(approval.id)
    assert json.dumps(exe.final_result["approval"]).count("delivered") == 1
