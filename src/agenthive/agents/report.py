"""Report agent: drafts prose over validated findings using evidence placeholders."""

from __future__ import annotations

import json
import uuid
from typing import Any

from agenthive.agents.prompts import REPORT_SYSTEM
from agenthive.domain.contracts import ReportDraft
from agenthive.graph.context import RunContext
from agenthive.llm.base import LLMRequest, Message, Tier

MAX_PATHS_PER_EVIDENCE = 40


async def draft_report(
    ctx: RunContext,
    *,
    objective: str,
    results: list[dict[str, Any]],
    evidence: dict[str, dict[str, Any]],
    feedback: str | None,
    tier: Tier,
    run_id: uuid.UUID | None,
) -> ReportDraft:
    used = {eid for r in results for f in r.get("findings", []) for eid in f["evidence_ids"]}
    catalog = {
        eid: {
            "source": meta.get("source_ref"),
            "summary": meta.get("summary", "")[:400],
            "numeric_paths": dict(list(meta.get("numbers", {}).items())[:MAX_PATHS_PER_EVIDENCE]),
        }
        for eid, meta in evidence.items()
        if eid in used
    }
    payload = {
        "objective": objective,
        "validated_results": [
            {
                "subtask": r["subtask_id"],
                "agent": r["agent"],
                "summary": r["summary"],
                "findings": r["findings"],
            }
            for r in results
        ],
        "evidence": catalog,
    }
    msgs = [Message("user", json.dumps(payload, default=str))]
    if feedback:
        msgs.append(Message("user", f"Fix these problems in a new draft:\n{feedback}"))
    resp = await ctx.llm_call(
        LLMRequest(
            system=REPORT_SYSTEM,
            messages=msgs,
            tier=tier,
            response_model=ReportDraft,
            max_output_tokens=8192,
            tags={"agent": "report"},
        ),
        run_id,
    )
    draft: ReportDraft = resp.parsed
    return draft
