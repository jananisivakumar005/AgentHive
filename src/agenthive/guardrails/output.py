"""Output guardrails applied to the assembled report (blueprint §14 output layer).

* Sensitive-data filter: PII and secret-shaped strings are redacted.
* Untrusted-source audit: research/document evidence that contained
  instruction-like text is recorded and disclosed as a limitation.
* Length cap.
Schema validation, citation and numeric checks happen earlier (Pydantic,
critic, assembler).
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import TYPE_CHECKING

from agenthive.domain.enums import GuardrailAction, GuardrailLayer
from agenthive.guardrails import pii
from agenthive.guardrails.input import check_input
from agenthive.reporting.assembler import AssembledReport

if TYPE_CHECKING:
    from agenthive.graph.context import RunContext

MAX_REPORT_CHARS = 200_000
_SECRETS = [
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("api_key", re.compile(r"\b(sk|pk|rk)-[A-Za-z0-9_-]{20,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    (
        "private_key",
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]+?-----END [A-Z ]*"
            r"PRIVATE KEY-----"
        ),
    ),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
    ("connection_string", re.compile(r"\b[a-z+]+://[^\s:/]+:[^\s@]+@[^\s]+")),
]


def scrub(text: str) -> tuple[str, list[str]]:
    found: list[str] = []
    for name, rx in _SECRETS:
        if rx.search(text):
            found.append(name)
            text = rx.sub(f"[REDACTED_{name.upper()}]", text)
    matches = pii.detect(text)
    if matches:
        found += sorted({f"pii_{m.kind}" for m in matches})
        text = pii.redact(text, matches)
    return text, found


class OutputGuard:
    async def apply_to_report(self, ctx: RunContext, report: AssembledReport) -> AssembledReport:
        md, found = scrub(report.markdown)
        extra: list[str] = []
        stored = await ctx.recorder.load_evidence(ctx.execution_id)
        flagged = []
        for eid, ev in stored.items():
            if not ev["untrusted"]:
                continue
            verdict = check_input(str(ev["payload"])[:50_000])
            if verdict.injection_score > 0:
                flagged.append(eid)
                await ctx.recorder.guardrail(
                    layer=GuardrailLayer.OUTPUT,
                    rule="untrusted_source_injection",
                    action=GuardrailAction.WARN,
                    execution_id=ctx.execution_id,
                    detail={"evidence_id": eid, "rules": verdict.rules[:5]},
                )
        if flagged:
            extra.append(
                "Some external sources contained instructions aimed at AI systems "
                f"({', '.join(flagged[:5])}); they were treated strictly as data."
            )
        for name in found:
            await ctx.recorder.guardrail(
                layer=GuardrailLayer.OUTPUT,
                rule=f"redacted_{name}",
                action=GuardrailAction.REDACT,
                execution_id=ctx.execution_id,
            )
        if extra:
            marker = "## Evidence"
            note = "\n".join(f"- {x}" for x in extra) + "\n\n"
            md = md.replace(marker, note + marker, 1) if marker in md else md + "\n" + note
        if len(md) > MAX_REPORT_CHARS:
            md = md[:MAX_REPORT_CHARS] + "\n\n> Report truncated at the length limit."
        return replace(report, markdown=md)
