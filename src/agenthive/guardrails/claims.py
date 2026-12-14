"""Deterministic claim verification: numbers and citations (blueprint §7.3, §14 output layer).

``check_numbers`` extracts every numeric token from a statement and requires it
to match a value present in the referenced evidence (rounding tolerant, with
%, k/M/B and thousands separators understood). A small allowlist covers
numbers that are not data claims: years, small ordinals ("top 5", "Q3"), and
numbers the user wrote in the objective itself.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass

_NUM = re.compile(
    r"(?<![\w.])(?P<sign>[-−])?(?P<cur>[$€£₹])?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"\s?(?P<suf>%|percent\b|[kKmMbB]\b|bn\b|million\b|billion\b|thousand\b)?"
)
_URL = re.compile(r"https?://[^\s\)\]\"'<>]+")
_MULT = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9}
REL_TOL = 0.005


@dataclass(frozen=True, slots=True)
class NumberToken:
    raw: str
    value: float
    decimals: int
    percent: bool


def extract_numbers(text: str) -> list[NumberToken]:
    out: list[NumberToken] = []
    for m in _NUM.finditer(text):
        num = m.group("num").replace(",", "")
        try:
            value = float(num)
        except ValueError:
            continue
        decimals = len(num.split(".")[1]) if "." in num else 0
        suf = (m.group("suf") or "").lower()
        if m.group("sign"):
            value = -value
        percent = suf in ("%", "percent")
        if suf in _MULT:
            value *= _MULT[suf]
            decimals = max(0, decimals - int(math.log10(_MULT[suf])))
        out.append(NumberToken(m.group(0).strip(), value, decimals, percent))
    return out


def is_exempt(tok: NumberToken, allow: set[float]) -> bool:
    v = tok.value
    if not tok.percent and tok.decimals == 0 and 1900 <= v <= 2100:
        return True  # years
    if not tok.percent and tok.decimals == 0 and 0 <= v <= 12:
        return True  # small ordinals / counts / quarters / months
    return v in allow


def _matches(tok: NumberToken, value: float) -> bool:
    candidates = [value]
    if tok.percent:
        candidates.append(value * 100)  # evidence ratio 0.184 vs "18.4%"
    for v in candidates:
        if v == 0:
            if tok.value == 0:
                return True
            continue
        if round(v, tok.decimals) == round(tok.value, tok.decimals):
            return True
        if abs(abs(v) - abs(tok.value)) <= REL_TOL * abs(v) and (v < 0) == (tok.value < 0):
            return True
        # Magnitude-suffixed statements ("1.2M") round coarsely.
        if tok.decimals <= 1 and abs(tok.value) >= 1000 and abs(v - tok.value) <= 0.05 * abs(v):
            return True
    return False


def unsupported_numbers(
    statement: str, evidence_values: Iterable[float], allow: set[float] | None = None
) -> list[str]:
    values = list(evidence_values)
    allow = allow or set()
    bad: list[str] = []
    for tok in extract_numbers(statement):
        if is_exempt(tok, allow):
            continue
        if not any(_matches(tok, v) for v in values):
            bad.append(tok.raw)
    return bad


def extract_urls(text: str) -> list[str]:
    return [u.rstrip(".,;:") for u in _URL.findall(text)]


def unsupported_urls(statement: str, evidence_urls: Iterable[str]) -> list[str]:
    known = {u.rstrip("/") for u in evidence_urls}
    return [u for u in extract_urls(statement) if u.rstrip("/") not in known]


def allowlist_from_text(*texts: str) -> set[float]:
    """Numbers the user supplied themselves are not claims by the agent."""
    return {t.value for text in texts for t in extract_numbers(text)}
