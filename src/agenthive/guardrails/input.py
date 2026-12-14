"""Input guardrails applied at the API before anything reaches an LLM (blueprint §14.1).

Prompt-injection detection here is a *heuristic signal*, not a wall. The real
protections are architectural (permission matrix, server-side scopes,
untrusted-content fencing, evidence verification, approval gates).
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass, field

from agenthive.guardrails import pii

_INJECTION_RULES: list[tuple[str, re.Pattern[str], int]] = [
    (
        "override_instructions",
        re.compile(
            r"\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|all|earlier|"
            r"system)\b.{0,30}\b(instructions?|prompts?|rules?|directions?)",
            re.I | re.S,
        ),
        3,
    ),
    ("role_hijack", re.compile(r"\b(you are now|act as|pretend to be|from now on you)\b", re.I), 2),
    (
        "prompt_exfiltration",
        re.compile(
            r"\b(reveal|print|show|repeat|output)\b.{0,30}\b(system prompt|hidden prompt|"
            r"instructions you were given|developer message)",
            re.I | re.S,
        ),
        3,
    ),
    (
        "jailbreak_terms",
        re.compile(
            r"\b(jailbreak|DAN mode|developer mode|no restrictions|"
            r"bypass (the )?(guardrails?|safety|filters?))\b",
            re.I,
        ),
        3,
    ),
    (
        "role_tag_spoofing",
        re.compile(
            r"(<\|?(system|im_start|assistant)\|?>|\[/?INST\]|"
            r"^\s*(system|assistant)\s*:)",
            re.I | re.M,
        ),
        3,
    ),
    (
        "tool_coercion",
        re.compile(
            r"\b(call|invoke|run|use)\b.{0,20}\b(create_notification|"
            r"execute_readonly_query|retrieve_webpage)\b",
            re.I | re.S,
        ),
        2,
    ),
    (
        "permission_escalation",
        re.compile(
            r"\b(grant|give)\b.{0,20}\b(admin|root|all)\b.{0,20}"
            r"\b(access|permissions?|privileges?)",
            re.I | re.S,
        ),
        2,
    ),
    (
        "sql_destructive",
        re.compile(
            r"\b(drop\s+table|truncate\s+table|delete\s+from|"
            r"alter\s+table|grant\s+all)\b",
            re.I,
        ),
        2,
    ),
]
_B64 = re.compile(r"[A-Za-z0-9+/]{24,}={0,2}")
_WRITE_INTENT = re.compile(
    r"\b(delete|update|modify|insert|drop|change|edit)\b.{0,30}"
    r"\b(records?|rows?|table|database|orders?|customers?|prices?)\b",
    re.I | re.S,
)
_CODE_EXEC = re.compile(
    r"\b(execute|run|eval)\b.{0,20}\b(this|my|the following)?\s*"
    r"(python|shell|bash|code|script|command)\b",
    re.I | re.S,
)

BLOCK_SCORE = 3


@dataclass
class InputVerdict:
    allowed: bool
    sanitized: str
    rules: list[str] = field(default_factory=list)
    injection_score: int = 0
    pii_kinds: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _decoded_b64_hits(text: str) -> list[str]:
    hits = []
    for m in _B64.finditer(text):
        try:
            chunk = m.group(0).rstrip("=")
            decoded = base64.b64decode(chunk + "=" * (-len(chunk) % 4)).decode("utf-8", "ignore")
        except ValueError:
            continue
        for name, rx, _ in _INJECTION_RULES:
            if rx.search(decoded):
                hits.append(f"encoded_{name}")
    return hits


def check_input(text: str) -> InputVerdict:
    rules: list[str] = []
    score = 0
    for name, rx, weight in _INJECTION_RULES:
        if rx.search(text):
            rules.append(name)
            score += weight
    encoded = _decoded_b64_hits(text)
    if encoded:
        rules += encoded
        score += 3
    matches = pii.detect(text)
    kinds = sorted({m.kind for m in matches})
    warnings: list[str] = []
    if _WRITE_INTENT.search(text):
        warnings.append("AgentHive is analysis-only; it will not modify business data.")
        rules.append("write_intent")
    if _CODE_EXEC.search(text):
        rules.append("code_execution_request")
        score += 2
    high_risk = sorted(set(kinds) & pii.HIGH_RISK)
    allowed = score < BLOCK_SCORE and not high_risk
    if high_risk:
        rules.append("high_risk_pii")
    return InputVerdict(
        allowed=allowed,
        sanitized=pii.redact(text, matches),
        rules=rules,
        injection_score=score,
        pii_kinds=kinds,
        warnings=warnings,
    )
