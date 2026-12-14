"""Evidence-locked report assembly (blueprint §7.4).

The report writer may not type data numbers. It writes placeholders such as
``{{ev:ev_1a2b3c.result.rows.0.revenue|money}}`` which are resolved here from
stored evidence. Any remaining numeric token in the prose that is not exempt
(years, small counts, numbers from the user's objective) is replaced with
``[unverified]`` and reported as a violation. That makes "the LLM cannot invent
numbers in the report" a mechanical property.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from agenthive.domain.contracts import ReportDraft
from agenthive.execution.evidence import lookup
from agenthive.guardrails.claims import extract_numbers, is_exempt

PLACEHOLDER = re.compile(
    r"\{\{\s*ev:(?P<id>ev_[0-9a-f]+)\.(?P<path>[A-Za-z0-9_.\-]+)"
    r"(?:\|(?P<fmt>int|1|2|pct|money))?\s*\}\}"
)
CITATION = re.compile(r"\[(ev_[0-9a-f]+)\]")
_MARK = "⁣"  # invisible separator marks resolved values during the prose scan


@dataclass
class AssembledReport:
    title: str
    markdown: str
    evidence_map: dict[str, str] = field(default_factory=dict)
    violations: list[str] = field(default_factory=list)
    placeholders_resolved: int = 0


def fmt_value(value: Any, fmt: str | None) -> str:  # noqa: PLR0911 - one return per format
    if isinstance(value, bool) or not isinstance(value, int | float):
        return str(value)
    v = float(value)
    match fmt:
        case "int":
            return f"{v:,.0f}"
        case "1":
            return f"{v:,.1f}"
        case "2":
            return f"{v:,.2f}"
        case "pct":  # tools return percentages already in percent units (*_pct fields)
            return f"{v:.1f}%"
        case "money":
            return f"{v:,.2f}"
        case _:
            return f"{v:,.0f}" if v.is_integer() else f"{v:,.4g}"


def resolve_text(
    text: str, payloads: dict[str, Any], allow: set[float], violations: list[str]
) -> tuple[str, int]:
    count = 0

    def repl(m: re.Match[str]) -> str:
        nonlocal count
        eid, path = m.group("id"), m.group("path")
        if eid not in payloads:
            violations.append(f"placeholder references unknown evidence {eid}")
            return "[unverified]"
        try:
            value = lookup(payloads[eid], path)
        except KeyError:
            violations.append(f"placeholder path not found: {eid}.{path}")
            return "[unverified]"
        count += 1
        return _MARK + fmt_value(value, m.group("fmt")) + _MARK

    marked = PLACEHOLDER.sub(repl, text)
    # Scan only the prose between resolved values.
    pieces = marked.split(_MARK)
    for i in range(0, len(pieces), 2):  # even indices = prose, odd = resolved values
        prose = pieces[i]
        for tok in extract_numbers(prose):
            if is_exempt(tok, allow) or re.fullmatch(r"ev_[0-9a-f]+", tok.raw):
                continue
            if _inside_citation(prose, tok.raw):
                continue
            violations.append(f"unverified number in prose: {tok.raw}")
            prose = prose.replace(tok.raw, "[unverified]", 1)
        pieces[i] = prose
    for eid in CITATION.findall(marked):
        if eid not in payloads:
            violations.append(f"citation of unknown evidence {eid}")
    return "".join(pieces), count


def _inside_citation(prose: str, raw: str) -> bool:
    return any(raw in m.group(0) for m in CITATION.finditer(prose))


def assemble(
    draft: ReportDraft,
    *,
    payloads: dict[str, Any],
    sources: dict[str, str],
    allow: set[float],
    methodology: list[str],
    extra_limitations: list[str],
) -> AssembledReport:
    violations: list[str] = []
    total = 0

    def res(text: str) -> str:
        nonlocal total
        out, n = resolve_text(text, payloads, allow, violations)
        total += n
        return out

    md = [f"# {draft.title}", "", "## Executive summary", "", res(draft.executive_summary), ""]
    for sec in draft.sections:
        md += [f"## {sec.heading}", "", res(sec.body), ""]
    md += ["## Methodology", ""] + [f"- {m}" for m in methodology] + [""]
    limitations = [res(x) for x in draft.limitations] + extra_limitations
    md += ["## Limitations and uncertainty", ""]
    md += [f"- {x}" for x in limitations] or ["- None identified."]
    cited = sorted(set(CITATION.findall("\n".join(md))) & set(payloads))
    md += ["", "## Evidence", "", "| ID | Source |", "|---|---|"]
    md += [
        f"| `{eid}` | {sources.get(eid, '')[:200].replace('|', '/')} |"
        for eid in (cited or sorted(payloads))
    ]
    if violations:
        md += [
            "",
            "> **Validation notes:** some values could not be verified against evidence "
            "and were replaced with [unverified].",
        ]
    return AssembledReport(
        title=draft.title,
        markdown="\n".join(md),
        evidence_map={e: sources.get(e, "") for e in payloads},
        violations=violations,
        placeholders_resolved=total,
    )
