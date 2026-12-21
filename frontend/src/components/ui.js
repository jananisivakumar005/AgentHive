import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { IconAlertTriangle } from "./Icons";
/* ------------------------------------------------------------------ layout */
export function PageHeader({ title, eyebrow, lede, actions, }) {
    return (_jsxs("header", { className: "flex flex-wrap items-end justify-between gap-4 pb-6 mb-6 border-b border-border", children: [_jsxs("div", { className: "min-w-0 max-w-3xl", children: [eyebrow && (_jsx("div", { className: "text-[11.5px] font-semibold uppercase tracking-[0.07em] text-accent-hover mb-1.5", children: eyebrow })), _jsx("h1", { className: "text-[1.65rem] leading-[1.18] font-[700] tracking-[-0.022em] text-ink", children: title }), lede && (_jsx("p", { className: "mt-1.5 text-[14.5px] text-ink-secondary max-w-[66ch] leading-relaxed", children: lede }))] }), actions && _jsx("div", { className: "flex flex-wrap items-center gap-2 shrink-0", children: actions })] }));
}
export function Section({ title, description, aside, children, className = "", }) {
    return (_jsxs("section", { className: `py-6 border-t border-border first:border-t-0 first:pt-0 ${className}`, children: [_jsxs("div", { className: "flex flex-wrap items-baseline justify-between gap-3 mb-4", children: [_jsxs("div", { children: [_jsx("h2", { className: "text-[0.98rem] font-[650] tracking-[-0.01em] text-ink", children: title }), description && _jsx("p", { className: "text-[13px] text-ink-muted mt-0.5", children: description })] }), aside && _jsx("div", { className: "text-[13px] text-ink-secondary", children: aside })] }), children] }));
}
/** Crisp horizontal KPI strip separated by single hairline rules (no box soup). */
export function MetricStrip({ items, }) {
    const tone = {
        default: "text-ink",
        accent: "text-accent-hover",
        bad: "text-bad",
        wait: "text-signal-ink",
        good: "text-good-ink",
    };
    return (_jsx("dl", { className: "grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 bg-surface border border-border rounded-lg overflow-hidden divide-x divide-y lg:divide-y-0 divide-border", children: items.map((item) => (_jsxs("div", { className: "px-4 py-3.5 min-w-0", children: [_jsx("dt", { className: "text-[12px] font-medium text-ink-muted truncate", children: item.label }), _jsx("dd", { className: `tnum mt-1 text-[1.35rem] leading-tight font-[650] tracking-[-0.02em] ${tone[item.accent ?? "default"]}`, children: item.value }), item.sub && _jsx("div", { className: "mt-1 text-[12px] text-ink-muted truncate", children: item.sub })] }, item.label))) }));
}
/** Compact label/value facts row. */
export function Facts({ items }) {
    return (_jsx("dl", { className: "flex flex-wrap gap-x-7 gap-y-3", children: items.map(([k, v]) => (_jsxs("div", { className: "min-w-0", children: [_jsx("dt", { className: "text-[11.5px] font-medium uppercase tracking-[0.04em] text-ink-muted", children: k }), _jsx("dd", { className: "tnum mt-0.5 text-[14px] font-semibold text-ink", children: v })] }, k))) }));
}
/** Raised surface panel used purposefully (reports, chart frames, modals). */
export function Panel({ children, className = "" }) {
    return (_jsx("div", { className: `bg-surface border border-border rounded-lg ${className}`, children: children }));
}
const TONE = {
    succeeded: "good", passed: "good", approved: "good", ok: "good", allow: "good", delivered: "good",
    failed: "bad", denied: "bad", rejected: "bad", block: "bad", error: "bad", timeout: "bad", dead: "bad",
    running: "busy", cancelling: "busy", leased: "busy",
    awaiting_approval: "wait", needs_approval: "wait", pending: "wait", partial: "part",
    needs_revision: "wait", warn: "wait", redact: "wait",
    queued: "idle", cancelled: "idle", skipped: "idle", expired: "idle",
};
const LABEL = {
    awaiting_approval: "Waiting for you",
    needs_approval: "Waiting for you",
    needs_revision: "Sent back",
    partial: "Partly done",
    block: "Blocked",
    warn: "Flagged",
    redact: "Redacted",
};
export const statusLabel = (v) => LABEL[v] ?? v.charAt(0).toUpperCase() + v.slice(1).replaceAll("_", " ");
/**
 * Status pill: always shape + color + text (accessible, never colour alone).
 */
export function Status({ value }) {
    const tone = TONE[value] ?? "idle";
    const pill = {
        good: "bg-good-wash text-good-ink border-good-border",
        bad: "bg-bad-wash text-bad-ink border-bad-border",
        busy: "bg-busy-wash text-busy-ink border-busy-border",
        wait: "bg-signal-wash text-signal-ink border-signal-border",
        part: "bg-good-wash/70 text-ink border-good-border",
        idle: "bg-surface-subtle text-ink-secondary border-border",
    }[tone];
    const mark = {
        good: _jsx("span", { className: "size-1.5 rounded-[2px] bg-good" }),
        bad: _jsx("span", { className: "size-1.5 rounded-[2px] bg-bad" }),
        busy: _jsx("span", { className: "size-1.5 rounded-full bg-busy breathe" }),
        wait: _jsx("span", { className: "size-1.5 rotate-45 bg-signal" }),
        part: (_jsx("span", { className: "size-2 border border-good rounded-[1px] bg-[linear-gradient(90deg,var(--color-good)_50%,transparent_50%)]" })),
        idle: _jsx("span", { className: "size-1.5 rounded-[2px] border border-ink-muted" }),
    }[tone];
    return (_jsxs("span", { className: `inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border px-2 py-0.5 text-[12px] font-medium leading-[1.35] ${pill}`, children: [_jsx("span", { "aria-hidden": true, className: "inline-grid place-items-center size-2.5 shrink-0", children: mark }), statusLabel(value)] }));
}
/* ----------------------------------------------------------------- actions */
export function Button({ children, variant = "primary", size = "md", className = "", ...rest }) {
    const styles = {
        primary: "bg-navy-900 text-white border border-navy-900 hover:bg-navy-800 active:bg-navy-950 disabled:bg-slate-300 disabled:border-slate-300 disabled:text-slate-500",
        accent: "bg-accent text-white border border-accent hover:bg-accent-hover disabled:opacity-50",
        quiet: "bg-surface text-ink border border-border-strong hover:bg-surface-subtle hover:border-slate-400 disabled:text-ink-muted disabled:bg-surface-subtle",
        danger: "bg-surface text-bad border border-bad/40 hover:bg-bad-wash hover:border-bad/60 disabled:opacity-50",
        ghost: "bg-transparent text-ink-secondary border border-transparent hover:bg-slate-200/60 hover:text-ink disabled:opacity-40",
    }[variant];
    const sizes = {
        sm: "h-8 px-2.5 text-[13px] rounded-md",
        md: "h-9 px-3.5 text-[13.5px] rounded-md",
        lg: "h-10 px-4.5 text-[14px] rounded-md",
    }[size];
    return (_jsx("button", { ...rest, className: `inline-flex items-center justify-center gap-1.5 font-medium transition-colors duration-150 cursor-pointer disabled:cursor-not-allowed ${styles} ${sizes} ${className}`, children: children }));
}
export const inputClass = "w-full rounded-md border border-border-strong bg-surface px-3 py-2 text-[14px] text-ink placeholder:text-ink-muted transition-colors hover:border-slate-400 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/15";
export function Field({ label, hint, children, }) {
    return (_jsxs("label", { className: "block", children: [_jsx("span", { className: "block text-[13px] font-medium text-ink mb-1.5", children: label }), children, hint && _jsx("span", { className: "block text-[12px] text-ink-muted mt-1", children: hint })] }));
}
export function Table({ head, rows, empty = "Nothing here yet.", compact = false, }) {
    if (!rows.length)
        return _jsx(Empty, { children: empty });
    const cols = head.map((h) => typeof h === "string" ? { label: h, num: false, className: "" } : { className: "", ...h });
    return (_jsx("div", { className: "bg-surface border border-border rounded-lg overflow-hidden", children: _jsx("div", { className: "overflow-x-auto thin-scroll", children: _jsxs("table", { className: "w-full text-[13.5px]", children: [_jsx("thead", { children: _jsx("tr", { className: "bg-surface-subtle border-b border-border", children: cols.map((c, i) => (_jsx("th", { scope: "col", className: `${compact ? "py-2 px-3" : "py-2.5 px-4"} text-[11.5px] font-semibold uppercase tracking-[0.04em] text-ink-muted whitespace-nowrap ${c.num ? "text-right" : "text-left"} ${c.className}`, children: c.label }, i))) }) }), _jsx("tbody", { className: "divide-y divide-rule-soft", children: rows.map((r, i) => (_jsx("tr", { className: "align-top transition-colors hover:bg-surface-subtle/90", children: r.map((cell, j) => (_jsx("td", { className: `${compact ? "py-2 px-3" : "py-3 px-4"} ${cols[j]?.num ? "text-right whitespace-nowrap tnum" : ""}`, children: cell }, j))) }, i))) })] }) }) }));
}
/* ---------------------------------------------------------------- feedback */
export function Empty({ icon, title, children, action, }) {
    return (_jsxs("div", { className: "bg-surface border border-dashed border-border-strong rounded-lg px-6 py-10 text-center", children: [icon && (_jsx("div", { className: "mx-auto mb-3 size-10 rounded-full bg-surface-subtle border border-border grid place-items-center text-ink-muted", children: icon })), title && _jsx("p", { className: "text-[14.5px] font-semibold text-ink mb-1", children: title }), _jsx("p", { className: "text-[13.5px] text-ink-secondary max-w-md mx-auto", children: children }), action && _jsx("div", { className: "mt-4 flex justify-center", children: action })] }));
}
export function Skeleton({ className = "h-4 w-full" }) {
    return _jsx("div", { "aria-hidden": true, className: `skeleton rounded ${className}` });
}
export function SkeletonStrip({ count = 5 }) {
    return (_jsx("div", { "aria-busy": "true", "aria-label": "Loading metrics", className: "grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 bg-surface border border-border rounded-lg divide-x divide-y lg:divide-y-0 divide-border", children: Array.from({ length: count }).map((_, i) => (_jsxs("div", { className: "px-4 py-3.5 space-y-2", children: [_jsx(Skeleton, { className: "h-3 w-20" }), _jsx(Skeleton, { className: "h-6 w-24" })] }, i))) }));
}
export function SkeletonTable({ rows = 5 }) {
    return (_jsxs("div", { "aria-busy": "true", "aria-label": "Loading data", className: "bg-surface border border-border rounded-lg divide-y divide-rule-soft overflow-hidden", children: [_jsxs("div", { className: "bg-surface-subtle px-4 py-3 flex gap-6", children: [_jsx(Skeleton, { className: "h-3 w-36" }), _jsx(Skeleton, { className: "h-3 w-20" }), _jsx(Skeleton, { className: "h-3 w-24 ml-auto" })] }), Array.from({ length: rows }).map((_, i) => (_jsxs("div", { className: "px-4 py-3.5 flex items-center gap-6", children: [_jsx(Skeleton, { className: "h-4 w-[45%]" }), _jsx(Skeleton, { className: "h-5 w-20 rounded-md" }), _jsx(Skeleton, { className: "h-4 w-16 ml-auto" })] }, i)))] }));
}
export function Loading({ what = "Loading" }) {
    return (_jsxs("div", { role: "status", "aria-live": "polite", className: "py-6 space-y-4", children: [_jsxs("span", { className: "sr-only", children: [what, "\u2026"] }), _jsx(SkeletonStrip, { count: 4 }), _jsx(SkeletonTable, { rows: 4 })] }));
}
export function ErrorNote({ error }) {
    if (!error)
        return null;
    const msg = error instanceof Error ? error.message : String(error);
    return (_jsxs("div", { role: "alert", className: "flex items-start gap-2.5 text-[13.5px] text-bad-ink bg-bad-wash border border-bad-border px-3.5 py-2.5 rounded-lg", children: [_jsx(IconAlertTriangle, { className: "size-4 text-bad mt-0.5 shrink-0" }), _jsx("span", { children: msg })] }));
}
export function Notice({ children, tone = "wait", }) {
    const cls = {
        wait: "bg-signal-wash border-signal-border text-signal-ink",
        info: "bg-busy-wash border-busy-border text-busy-ink",
        good: "bg-good-wash border-good-border text-good-ink",
    }[tone];
    const bar = {
        wait: "bg-signal",
        info: "bg-busy",
        good: "bg-good",
    }[tone];
    return (_jsxs("div", { className: `relative flex items-start gap-3 text-[13.5px] border rounded-lg pl-4 pr-3.5 py-2.5 overflow-hidden ${cls}`, children: [_jsx("span", { "aria-hidden": true, className: `absolute inset-y-0 left-0 w-1 ${bar}` }), _jsx("div", { className: "min-w-0 flex-1", children: children })] }));
}
/* -------------------------------------------------------------- formatting */
/** "business_analytics" -> "Business analytics"; keeps known acronyms upper-case. */
export const humanize = (s) => !s
    ? "–"
    : s
        .replaceAll("_", " ")
        .replace(/\b(pii|sql|url|mcp|llm|ssrf)\b/gi, (m) => m.toUpperCase())
        .replace(/^./, (c) => c.toUpperCase());
export const fmtUsd = (v) => {
    if (v == null)
        return "–";
    const n = Number(v);
    if (n === 0)
        return "$0";
    return n < 0.01 ? `$${n.toFixed(4)}` : `$${n.toFixed(2)}`;
};
const DT = new Intl.DateTimeFormat(undefined, {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
});
export const fmtTime = (s) => (s ? DT.format(new Date(s)) : "–");
export const fmtNum = (v) => (v == null ? "–" : v.toLocaleString());
export const fmtMs = (ms) => ms == null ? "–" : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)} s`;
export const fmtSec = (s) => s == null ? "–" : fmtMs(Math.round(s * 1000));
