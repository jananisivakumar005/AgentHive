"""Evidence helpers: IDs, hashing, numeric flattening, path lookup.

Every tool output becomes an evidence record. Findings and report numbers may
only reference values that exist here; ``lookup`` resolves a placeholder path
such as ``rows.0.revenue`` against the stored payload.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

MAX_NUMBERS = 400
_URL = re.compile(r"https?://[^\s\"'<>]+")


def evidence_id() -> str:
    import secrets

    return f"ev_{secrets.token_hex(6)}"


def content_hash(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def flatten_numbers(
    payload: Any, prefix: str = "", out: dict[str, float] | None = None
) -> dict[str, float]:
    out = {} if out is None else out
    if len(out) >= MAX_NUMBERS:
        return out
    if isinstance(payload, bool):
        return out
    if isinstance(payload, int | float):
        if math.isfinite(float(payload)):
            out[prefix or "value"] = float(payload)
        return out
    if isinstance(payload, dict):
        for k, v in payload.items():
            flatten_numbers(v, f"{prefix}.{k}" if prefix else str(k), out)
    elif isinstance(payload, list):
        for i, v in enumerate(payload[:200]):
            flatten_numbers(v, f"{prefix}.{i}" if prefix else str(i), out)
    return out


def extract_urls(payload: Any, limit: int = 50) -> list[str]:
    found: list[str] = []
    text = json.dumps(payload, default=str)
    for m in _URL.finditer(text):
        url = m.group(0).rstrip(".,);]")
        if url not in found:
            found.append(url)
        if len(found) >= limit:
            break
    return found


def lookup(payload: Any, path: str) -> Any:
    """Resolve ``a.0.b`` in nested dict/list. Raises KeyError if absent."""
    cur = payload
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            raise KeyError(path)
    return cur


def summarize(payload: Any, limit: int = 600) -> str:
    text = json.dumps(payload, default=str)
    return text if len(text) <= limit else text[: limit - 3] + "..."
