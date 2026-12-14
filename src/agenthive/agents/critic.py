"""Critic: deterministic hard gates first, LLM soft review second (blueprint §7.3).

The LLM soft score can only *block* approval (score below threshold), never
override a failed hard check. Its score is recorded for analysis but is not
used as a ground-truth reward (blueprint §13.5).
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from agenthive.agents.prompts import CRITIC_SYSTEM
from agenthive.domain.contracts import AgentResult, CheckResult, CriticVerdict, SoftReview
from agenthive.domain.enums import AgentName, EvidenceKind
from agenthive.graph.context import RunContext
from agenthive.guardrails.claims import (
    allowlist_from_text,
    unsupported_numbers,
    unsupported_urls,
)
from agenthive.llm.base import LLMRequest, Message, Tier
from agenthive.tools.gateway import ToolCallContext

SOFT_THRESHOLD = 0.5


def deterministic_checks(
    result: AgentResult, evidence: dict[str, dict[str, Any]], allowed_ids: set[str], user_text: str
) -> list[CheckResult]:
    checks: list[CheckResult] = []
    checks.append(
        CheckResult(
            name="has_findings",
            hard=True,
            passed=result.status != "succeeded" or bool(result.findings),
            detail="" if result.findings else "no findings returned",
        )
    )
    dangling = sorted(
        {eid for f in result.findings for eid in f.evidence_ids if eid not in allowed_ids}
    )
    checks.append(
        CheckResult(
            name="evidence_refs_resolve",
            hard=True,
            passed=not dangling,
            detail=f"unknown evidence ids: {dangling[:5]}" if dangling else "",
        )
    )
    allow = allowlist_from_text(user_text)
    bad_numbers: list[str] = []
    bad_urls: list[str] = []
    for f in result.findings:
        refs = [evidence[e] for e in f.evidence_ids if e in evidence]
        values = [v for r in refs for v in r.get("numbers", {}).values()]
        bad_numbers += unsupported_numbers(f.statement, values, allow)
        urls = [u for r in refs for u in r.get("urls", [])]
        bad_urls += unsupported_urls(f.statement, urls)
    checks.append(
        CheckResult(
            name="numbers_match_evidence",
            hard=True,
            passed=not bad_numbers,
            detail=f"unsupported numbers: {bad_numbers[:8]}" if bad_numbers else "",
        )
    )
    checks.append(
        CheckResult(
            name="urls_from_evidence",
            hard=True,
            passed=not bad_urls,
            detail=f"uncited urls: {bad_urls[:5]}" if bad_urls else "",
        )
    )
    return checks


async def recompute_check(
    ctx: RunContext, result: AgentResult, evidence: dict[str, dict[str, Any]]
) -> CheckResult | None:
    """Re-run one deterministic statistic and compare (detects tampered/stale evidence)."""
    for eid in result.evidence_ids:
        meta = evidence.get(eid)
        if (
            not meta
            or meta.get("kind") != EvidenceKind.STATISTIC.value
            or meta.get("tool") != "calculate_statistics"
        ):
            continue
        stored = await ctx.recorder.load_evidence(ctx.execution_id, [eid])
        payload = stored.get(eid, {}).get("payload", {})
        args = payload.get("_args")
        if not isinstance(args, dict):
            return None
        outcome = await ctx.tools.call(
            ToolCallContext(
                execution_id=ctx.execution_id,
                user_id=ctx.user_id,
                role=ctx.role,
                agent=AgentName.CRITIC,
                subtask_id=result.subtask_id,
            ),
            "calculate_statistics",
            args,
        )
        same = outcome.ok and json.dumps(outcome.data, sort_keys=True, default=str) == json.dumps(
            payload.get("result"), sort_keys=True, default=str
        )
        return CheckResult(
            name="recompute_statistics",
            hard=True,
            passed=same,
            detail="" if same else f"recomputation of {eid} differs",
        )
    return None


async def review(
    ctx: RunContext,
    *,
    subtask: dict[str, Any],
    result: AgentResult,
    evidence: dict[str, dict[str, Any]],
    allowed_ids: set[str],
    objective: str,
    revisions_left: int,
    tier: Tier,
    run_id: uuid.UUID | None,
) -> CriticVerdict:
    checks = deterministic_checks(
        result, evidence, allowed_ids, objective + " " + subtask["description"]
    )
    if all(c.passed for c in checks):
        recompute = await recompute_check(ctx, result, evidence)
        if recompute is not None:
            checks.append(recompute)
    hard_ok = all(c.passed for c in checks if c.hard)

    soft: SoftReview | None = None
    if hard_ok:
        payload = {
            "subtask": {
                k: subtask[k] for k in ("description", "expected_output", "success_criteria")
            },
            "summary": result.summary,
            "findings": [f.model_dump() for f in result.findings],
            "evidence": {
                e: {
                    "summary": evidence[e].get("summary", "")[:800],
                    "untrusted": evidence[e].get("untrusted"),
                }
                for e in result.evidence_ids
                if e in evidence
            },
            "deterministic_checks": [c.model_dump() for c in checks],
        }
        resp = await ctx.llm_call(
            LLMRequest(
                system=CRITIC_SYSTEM,
                messages=[Message("user", json.dumps(payload, default=str))],
                tier=tier,
                response_model=SoftReview,
                tags={"agent": "critic", "subtask": subtask["id"]},
            ),
            run_id,
        )
        soft = resp.parsed

    approved = hard_ok and soft is not None and soft.score >= SOFT_THRESHOLD
    if approved:
        decision = "approve"
    elif revisions_left > 0:
        decision = "revise"
    else:
        decision = "reject"
    feedback_parts = [f"- {c.name}: {c.detail}" for c in checks if not c.passed]
    if soft and not approved:
        feedback_parts += [f"- unsupported: {u}" for u in soft.unsupported_claims]
        feedback_parts += [f"- missing: {m}" for m in soft.missing]
        if soft.feedback:
            feedback_parts.append(soft.feedback)
    return CriticVerdict(
        subtask_id=subtask["id"],
        decision=decision,
        checks=checks,
        soft=soft,
        feedback="\n".join(feedback_parts)[:1000],
    )
