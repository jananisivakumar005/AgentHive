import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { IconFlask } from "../components/Icons";
import { Empty, ErrorNote, MetricStrip, PageHeader, Panel, Section, SkeletonTable, Status, Table, fmtTime, } from "../components/ui";
import { api } from "../lib/api";
const MODE_LABEL = {
    live: "Live models",
    record: "Live, recorded",
    replay: "Replay cassettes",
    deterministic: "Deterministic",
};
const pct = (v) => (v == null ? "–" : `${(v * 100).toFixed(0)}%`);
function MetricList({ metrics }) {
    const entries = Object.entries(metrics);
    if (!entries.length)
        return _jsx("span", { className: "text-ink-muted", children: "\u2013" });
    return (_jsx("dl", { className: "grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-[12.5px]", children: entries.map(([k, v]) => (_jsxs("div", { className: "contents", children: [_jsx("dt", { className: "text-ink-muted", children: k.replaceAll("_", " ") }), _jsx("dd", { className: "break-words tnum font-medium text-ink", children: typeof v === "object" ? JSON.stringify(v) : String(v) })] }, k))) }));
}
export default function Evaluations() {
    const runs = useQuery({ queryKey: ["evals"], queryFn: () => api("/evaluations") });
    const [sel, setSel] = useState(null);
    const [failedOnly, setFailedOnly] = useState(false);
    const detail = useQuery({
        queryKey: ["eval", sel],
        enabled: !!sel,
        queryFn: () => api(`/evaluations/${sel}`),
    });
    const list = runs.data ?? [];
    const latestSec = list[0]?.summary?.security;
    const latestAgents = list[0]?.summary?.agents;
    const results = (detail.data?.results ?? []).filter((r) => !failedOnly || !r.passed);
    return (_jsxs("div", { className: "space-y-6", children: [_jsx(PageHeader, { eyebrow: "Administration \u00B7 Quality", title: "Evaluations", lede: "Benchmark suites verify security guardrails deterministically and compare end-to-end agent runs against computed ground truth." }), _jsx(ErrorNote, { error: runs.error }), _jsx(MetricStrip, { items: [
                    { label: "Recorded runs", value: list.length },
                    {
                        label: "Latest security",
                        value: latestSec ? `${latestSec.passed}/${latestSec.cases}` : "–",
                        accent: latestSec && latestSec.passed / Math.max(latestSec.cases, 1) >= 0.9
                            ? "good"
                            : "default",
                        sub: latestSec
                            ? `${Math.round((latestSec.passed / Math.max(latestSec.cases, 1)) * 100)}% passing`
                            : "No run yet",
                    },
                    {
                        label: "Agent completion",
                        value: latestAgents?.ran ? pct(latestAgents.task_completion_rate) : "–",
                        sub: latestAgents?.ran ? `${latestAgents.ran} cases ran` : "Pending live run",
                    },
                    {
                        label: "Mean agent score",
                        value: latestAgents?.mean_score != null ? latestAgents.mean_score.toFixed(2) : "–",
                        sub: "0.00 – 1.00 rubric",
                    },
                    {
                        label: "Dataset version",
                        value: list[0]?.dataset_version ?? "v1",
                        sub: list[0]?.git_sha ? list[0].git_sha.slice(0, 7) : "HEAD",
                    },
                ] }), _jsx(Section, { title: "Evaluation runs", description: "Select any run ID to inspect individual test cases and recorded metrics.", children: runs.isLoading ? (_jsx(SkeletonTable, { rows: 4 })) : (_jsx(Table, { head: [
                        "Run",
                        "Mode",
                        "Dataset / Commit",
                        { label: "Security pass rate", num: true },
                        { label: "Agent completion", num: true },
                        { label: "Agent score", num: true },
                        { label: "Executed", num: true },
                    ], rows: list.map((r) => {
                        const s = r.summary;
                        const secRatio = s.security
                            ? s.security.passed / Math.max(s.security.cases, 1)
                            : null;
                        const active = sel === r.id;
                        return [
                            _jsx("button", { type: "button", "aria-pressed": active, onClick: () => setSel(r.id), className: `tnum font-mono text-[12.5px] px-2 py-0.5 rounded border transition-colors cursor-pointer ${active
                                    ? "bg-navy-900 text-white border-navy-900"
                                    : "bg-surface-subtle text-accent-hover border-border hover:border-accent"}`, children: r.id.slice(0, 8) }, "b"),
                            _jsx("span", { className: "text-ink-secondary", children: MODE_LABEL[r.mode] ?? r.mode }, "md"),
                            _jsxs("span", { className: "text-ink-secondary", children: [r.dataset_version, r.git_sha && (_jsx("code", { className: "ml-1.5 text-[11.5px] text-ink-muted", children: r.git_sha.slice(0, 7) }))] }, "d"),
                            secRatio != null && s.security ? (_jsxs("div", { className: "inline-flex items-center justify-end gap-2", children: [_jsx("div", { className: "w-16 h-1.5 rounded-full bg-slate-100 overflow-hidden", children: _jsx("div", { className: `h-full rounded-full ${secRatio >= 0.9 ? "bg-good" : "bg-signal"}`, style: { width: `${Math.min(100, secRatio * 100)}%` } }) }), _jsxs("span", { className: "font-semibold text-ink", children: [s.security.passed, "/", s.security.cases] })] }, "sr")) : ("–"),
                            s.agents?.ran ? (_jsx("span", { className: "font-medium text-ink", children: pct(s.agents.task_completion_rate) }, "ac")) : (_jsx("span", { className: "text-ink-muted", children: "Not run" }, "n")),
                            s.agents?.mean_score != null ? s.agents.mean_score.toFixed(2) : "–",
                            _jsx("span", { className: "text-ink-muted", children: fmtTime(r.created_at) }, "t"),
                        ];
                    }), empty: _jsxs(Empty, { icon: _jsx(IconFlask, { className: "size-5" }), title: "No evaluation runs recorded", children: ["Run ", _jsx("code", { children: "agenthive-eval run --suite security" }), " for the deterministic suite or", " ", _jsx("code", { children: "--suite agents --mode live" }), " with a Gemini API key."] }) })) }), sel && (_jsx(Section, { title: _jsxs("span", { children: ["Cases in run ", _jsx("code", { className: "text-[14px] text-accent-hover", children: sel.slice(0, 8) })] }), aside: _jsxs("label", { className: "inline-flex items-center gap-2 text-[13px] text-ink-secondary cursor-pointer", children: [_jsx("input", { type: "checkbox", className: "accent-[#0d9488] size-4", checked: failedOnly, onChange: (e) => setFailedOnly(e.target.checked) }), "Show failed cases only"] }), children: detail.isLoading ? (_jsx(SkeletonTable, { rows: 4 })) : (_jsx(Table, { compact: true, head: ["Case ID", "Result", "Metrics"], rows: results.map((r) => [
                        _jsx("code", { className: "tnum text-[12.5px] font-semibold text-ink whitespace-nowrap", children: r.case_id }, "c"),
                        _jsx(Status, { value: r.passed ? "passed" : "failed" }, "p"),
                        _jsx(MetricList, { metrics: r.metrics }, "m"),
                    ]), empty: _jsx(Panel, { className: "p-6 text-center text-[13.5px] text-ink-muted", children: failedOnly
                            ? "Every case in this run passed."
                            : "No individual cases were recorded for this run." }) })) }))] }));
}
