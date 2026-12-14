"""Deterministic analytics used by the Analytics MCP server.

Pure functions over pandas DataFrames: same input, same output, no LLM. Every
result names its method and parameters so the report can state them.
"""

from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np
import pandas as pd

from agenthive.mcp_servers.common import ToolInputError

Z95 = 1.959963984540054  # normal approximation for 95% CIs (documented)
MAX_GROUPS = 200


def _num(df: pd.DataFrame, col: str) -> pd.Series:
    if col not in df.columns:
        raise ToolInputError(f"column '{col}' not found; columns: {list(df.columns)[:40]}")
    s = pd.to_numeric(df[col], errors="coerce")
    if s.notna().sum() == 0:
        raise ToolInputError(f"column '{col}' has no numeric values")
    return s


def _dates(df: pd.DataFrame, col: str) -> pd.Series:
    if col not in df.columns:
        raise ToolInputError(f"column '{col}' not found")
    d = pd.to_datetime(df[col], errors="coerce")
    if d.notna().sum() == 0:
        raise ToolInputError(f"column '{col}' has no parseable dates")
    return d


def _r(x: float | None, nd: int = 6) -> float | None:
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return None
    return round(float(x), nd)


def apply_filters(df: pd.DataFrame, filters: dict[str, Any] | None) -> pd.DataFrame:
    """Equality / membership filters only (no expressions are evaluated)."""
    for col, val in (filters or {}).items():
        if col not in df.columns:
            raise ToolInputError(f"filter column '{col}' not found")
        df = df[df[col].isin(val)] if isinstance(val, list) else df[df[col] == val]
    return df


def describe(s: pd.Series) -> dict[str, Any]:
    s = s.dropna()
    return {
        "count": int(s.count()),
        "sum": _r(s.sum()),
        "mean": _r(s.mean()),
        "median": _r(s.median()),
        "std": _r(s.std(ddof=1)) if len(s) > 1 else None,
        "min": _r(s.min()),
        "max": _r(s.max()),
        "p25": _r(s.quantile(0.25)),
        "p75": _r(s.quantile(0.75)),
    }


def calculate_statistics(
    df: pd.DataFrame, columns: list[str], group_by: str | None, filters: dict[str, Any] | None
) -> dict[str, Any]:
    df = apply_filters(df, filters)
    if group_by is None:
        return {"rows": len(df), "stats": {c: describe(_num(df, c)) for c in columns}}
    if group_by not in df.columns:
        raise ToolInputError(f"group_by column '{group_by}' not found")
    groups = df.groupby(group_by, dropna=False)
    if groups.ngroups > MAX_GROUPS:
        raise ToolInputError(f"too many groups ({groups.ngroups} > {MAX_GROUPS})")
    return {
        "rows": len(df),
        "group_by": group_by,
        "groups": {str(k): {c: describe(_num(g, c)) for c in columns} for k, g in groups},
    }


def detect_anomalies(
    df: pd.DataFrame,
    column: str,
    method: Literal["iqr", "zscore"],
    threshold: float,
    id_column: str | None,
) -> dict[str, Any]:
    s = _num(df, column)
    valid = s.dropna()
    if method == "iqr":
        q1, q3 = valid.quantile(0.25), valid.quantile(0.75)
        iqr = q3 - q1
        lo, hi = q1 - threshold * iqr, q3 + threshold * iqr
        mask = (s < lo) | (s > hi)
        bounds = {"lower": _r(lo), "upper": _r(hi), "q1": _r(q1), "q3": _r(q3)}
    else:
        mu, sd = valid.mean(), valid.std(ddof=1)
        if not sd or not math.isfinite(sd):
            return {"method": method, "anomalies": [], "count": 0, "note": "zero variance"}
        z = (s - mu) / sd
        mask = z.abs() > threshold
        bounds = {"mean": _r(mu), "std": _r(sd)}
    idx = s[mask].index[:50]
    out = []
    for i in idx:
        item: dict[str, Any] = {"row": int(i), "value": _r(s[i])}
        if id_column and id_column in df.columns:
            item["id"] = str(df.at[i, id_column])
        out.append(item)
    return {
        "method": method,
        "threshold": threshold,
        "bounds": bounds,
        "count": int(mask.sum()),
        "share_pct": _r(100 * mask.sum() / max(len(valid), 1), 3),
        "anomalies": out,
    }


def _series(df: pd.DataFrame, date_col: str, value_col: str, freq: str, agg: str) -> pd.Series:
    d = _dates(df, date_col)
    v = _num(df, value_col)
    frame = pd.DataFrame({"d": d, "v": v}).dropna()
    rule = {"M": "MS", "Q": "QS", "W": "W-MON", "D": "D", "Y": "YS"}[freq]
    grouped = frame.set_index("d")["v"].resample(rule)
    return grouped.sum() if agg == "sum" else grouped.mean()


def analyse_trends(
    df: pd.DataFrame,
    date_column: str,
    value_column: str,
    freq: Literal["D", "W", "M", "Q", "Y"],
    agg: Literal["sum", "mean"],
) -> dict[str, Any]:
    series = _series(df, date_column, value_column, freq, agg)
    if len(series) < 3:
        raise ToolInputError("need at least 3 periods for a trend")
    y = series.to_numpy(dtype=float)
    x = np.arange(len(y), dtype=float)
    slope, intercept = np.polyfit(x, y, 1)
    resid = y - (slope * x + intercept)
    se = math.sqrt((resid @ resid) / max(len(y) - 2, 1) / ((x - x.mean()) @ (x - x.mean())))
    first, last = y[0], y[-1]
    peak_i, trough_i = int(np.argmax(y)), int(np.argmin(y))
    labels = [p.strftime("%Y-%m-%d") for p in series.index]
    pct_changes = series.pct_change().replace([np.inf, -np.inf], np.nan)
    worst = pct_changes.idxmin() if pct_changes.notna().any() else None
    return {
        "method": "OLS linear trend over period aggregates; 95% CI via normal approximation",
        "freq": freq,
        "agg": agg,
        "periods": len(y),
        "series": [{"period": lbl, "value": _r(v, 4)} for lbl, v in zip(labels, y, strict=True)],
        "slope_per_period": _r(slope),
        "slope_ci95": [_r(slope - Z95 * se), _r(slope + Z95 * se)],
        "direction": "increasing"
        if slope - Z95 * se > 0
        else "decreasing"
        if slope + Z95 * se < 0
        else "no significant trend",
        "first_value": _r(first),
        "last_value": _r(last),
        "change_pct": _r(100 * (last - first) / first) if first else None,
        "peak": {"period": labels[peak_i], "value": _r(y[peak_i])},
        "trough": {"period": labels[trough_i], "value": _r(y[trough_i])},
        "largest_drop": {
            "period": worst.strftime("%Y-%m-%d"),
            "change_pct": _r(100 * pct_changes[worst]),
        }
        if worst is not None
        else None,
    }


def compare_periods(
    df: pd.DataFrame,
    date_column: str,
    value_column: str,
    period_a: tuple[str, str],
    period_b: tuple[str, str],
    segment_by: str | None,
) -> dict[str, Any]:
    d = _dates(df, date_column)
    v = _num(df, value_column)
    frame = pd.DataFrame({"d": d, "v": v})
    if segment_by:
        if segment_by not in df.columns:
            raise ToolInputError(f"segment column '{segment_by}' not found")
        frame["seg"] = df[segment_by].astype(str)

    def window(p: tuple[str, str]) -> pd.DataFrame:
        start, end = pd.Timestamp(p[0]), pd.Timestamp(p[1])
        if end < start:
            raise ToolInputError("period end before start")
        return frame[(frame["d"] >= start) & (frame["d"] <= end)]

    a, b = window(period_a), window(period_b)

    def delta(x: float, y: float) -> dict[str, Any]:
        return {
            "a": _r(x),
            "b": _r(y),
            "abs_change": _r(y - x),
            "change_pct": _r(100 * (y - x) / x) if x else None,
        }

    out: dict[str, Any] = {
        "period_a": list(period_a),
        "period_b": list(period_b),
        "rows_a": len(a),
        "rows_b": len(b),
        "total": delta(float(a["v"].sum()), float(b["v"].sum())),
        "mean": delta(float(a["v"].mean() or 0), float(b["v"].mean() or 0)),
    }
    if segment_by:
        sa_, sb_ = a.groupby("seg")["v"].sum(), b.groupby("seg")["v"].sum()
        segs = sorted(set(sa_.index) | set(sb_.index))[:MAX_GROUPS]
        rows = [
            {"segment": s, **delta(float(sa_.get(s, 0.0)), float(sb_.get(s, 0.0)))} for s in segs
        ]
        rows.sort(key=lambda r: r["abs_change"] or 0)
        out["segments"] = rows
        out["largest_decline"] = rows[0] if rows else None
    return out
