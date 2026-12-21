import { Fragment as _Fragment, jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis, } from "recharts";
import { ErrorNote, MetricStrip, PageHeader, Panel, Section, SkeletonStrip, SkeletonTable, Status, Table, fmtMs, fmtNum, fmtSec, fmtUsd, humanize, } from "../components/ui";
import { agentColor, agentLabel, agentOrder } from "../lib/agents";
import { api } from "../lib/api";
const AXIS = { fontSize: 11.5, fill: "#64748b" };
function ChartTip({ active, payload, label, }) {
    if (!active || !payload?.length)
        return null;
    return (_jsxs("div", { className: "rounded-lg bg-navy-950 border border-navy-700 text-white text-[12.5px] px-3 py-2 shadow-xl", children: [_jsx("div", { className: "font-semibold mb-1", children: label }), payload.map((p) => (_jsxs("div", { className: "text-slate-300 tnum flex items-center justify-between gap-4", children: [_jsx("span", { children: p.name }), _jsx("span", { className: "font-semibold text-white", children: p.value })] }, p.name)))] }));
}
const shortDate = (d) => new Date(d).toLocaleDateString(undefined, { day: "numeric", month: "short" });
export default function Dashboard() {
    const q = useQuery({
        queryKey: ["metrics"],
        queryFn: () => api("/metrics?days=30"),
        refetchInterval: 15000,
    });
    if (q.error)
        return _jsx(ErrorNote, { error: q.error });
    const m = q.data;
    if (!m) {
        return (_jsxs("div", { className: "space-y-6", children: [_jsx(SkeletonStrip, { count: 5 }), _jsx(SkeletonTable, { rows: 5 })] }));
    }
    const s = m.executions.by_status;
    const ok = s.succeeded ?? 0;
    const failed = s.failed ?? 0;
    const partial = s.partial ?? 0;
    const successRate = m.executions.total
        ? Math.round((ok / m.executions.total) * 100)
        : null;
    const daily = m.daily.map((d) => ({
        date: shortDate(d.date),
        Succeeded: d.succeeded,
        Other: d.executions - d.succeeded,
    }));
    const agents = [...m.agents]
        .sort((a, b) => agentOrder(a.agent) - agentOrder(b.agent))
        .map((a) => ({ ...a, name: agentLabel(a.agent) }));
    const sec = m.latest_evaluation?.summary?.security;
    const lede = m.executions.total
        ? `${fmtNum(m.executions.total)} executions over the last 30 days · ${fmtNum(ok)} succeeded · ${fmtNum(partial)} partial · ${fmtNum(failed)} failed.`
        : "No executions recorded in the last 30 days. Metrics populate automatically from SQL once tasks run.";
    return (_jsxs("div", { className: "space-y-6", children: [_jsx(PageHeader, { eyebrow: "Administration \u00B7 30-day window", title: "Platform analytics", lede: _jsxs(_Fragment, { children: [lede, " ", _jsx("span", { className: "text-ink-muted", children: "Computed directly from recorded telemetry." })] }) }), _jsx(MetricStrip, { items: [
                    {
                        label: "Success rate",
                        value: successRate != null ? `${successRate}%` : "–",
                        accent: successRate != null && successRate >= 80 ? "good" : "default",
                        sub: `${fmtNum(ok)} of ${fmtNum(m.executions.total)} tasks`,
                    },
                    { label: "Avg duration", value: fmtSec(m.executions.avg_duration_s) },
                    { label: "P95 duration", value: fmtSec(m.executions.p95_duration_s) },
                    {
                        label: "Total spend",
                        value: fmtUsd(m.estimated_cost_usd),
                        sub: `${fmtNum(m.tokens.input + m.tokens.output)} tokens`,
                    },
                    {
                        label: "Dead-letter jobs",
                        value: m.dead_letter_jobs,
                        accent: m.dead_letter_jobs > 0 ? "bad" : "default",
                        sub: m.dead_letter_jobs > 0 ? "Needs requeue review" : "Queue healthy",
                    },
                ] }), _jsxs("div", { className: "grid gap-6 lg:grid-cols-2", children: [_jsxs(Panel, { className: "p-5", children: [_jsxs("div", { className: "flex items-baseline justify-between mb-4", children: [_jsxs("div", { children: [_jsx("h2", { className: "text-[0.98rem] font-[650] text-ink", children: "Execution volume" }), _jsx("p", { className: "text-[12.5px] text-ink-muted", children: "Daily succeeded vs non-succeeded tasks" })] }), daily.length > 0 && (_jsxs("div", { className: "flex items-center gap-4 text-[12px] text-ink-secondary", children: [_jsxs("span", { className: "inline-flex items-center gap-1.5", children: [_jsx("span", { className: "size-2.5 rounded-[2px] bg-good" }), "Succeeded"] }), _jsxs("span", { className: "inline-flex items-center gap-1.5", children: [_jsx("span", { className: "size-2.5 rounded-[2px] bg-slate-300" }), "Other"] })] }))] }), daily.length ? (_jsx("div", { className: "h-60", children: _jsx(ResponsiveContainer, { children: _jsxs(BarChart, { data: daily, barCategoryGap: 6, margin: { left: -18, right: 4, top: 4 }, children: [_jsx(CartesianGrid, { vertical: false, stroke: "#eef2f6" }), _jsx(XAxis, { dataKey: "date", tick: AXIS, tickLine: false, axisLine: { stroke: "#e2e8f0" }, minTickGap: 16 }), _jsx(YAxis, { allowDecimals: false, tick: AXIS, tickLine: false, axisLine: false }), _jsx(Tooltip, { content: _jsx(ChartTip, {}), cursor: { fill: "#f1f5f9" } }), _jsx(Bar, { dataKey: "Succeeded", stackId: "a", fill: "#059669" }), _jsx(Bar, { dataKey: "Other", stackId: "a", fill: "#cbd5e1", radius: [3, 3, 0, 0] })] }) }) })) : (_jsx("div", { className: "h-48 grid place-items-center text-[13.5px] text-ink-muted", children: "No execution history in this window." }))] }), _jsxs(Panel, { className: "p-5", children: [_jsxs("div", { className: "mb-4", children: [_jsx("h2", { className: "text-[0.98rem] font-[650] text-ink", children: "Agent utilization" }), _jsx("p", { className: "text-[12.5px] text-ink-muted", children: "Total recorded runs per specialist" })] }), agents.length ? (_jsx("div", { style: { height: Math.max(180, agents.length * 38 + 20) }, children: _jsx(ResponsiveContainer, { children: _jsxs(BarChart, { data: agents, layout: "vertical", margin: { left: 0, right: 20 }, barCategoryGap: 8, children: [_jsx(CartesianGrid, { horizontal: false, stroke: "#eef2f6" }), _jsx(XAxis, { type: "number", allowDecimals: false, tick: AXIS, tickLine: false, axisLine: false }), _jsx(YAxis, { type: "category", dataKey: "name", width: 106, tick: { fontSize: 12.5, fill: "#0f172a" }, tickLine: false, axisLine: false }), _jsx(Tooltip, { content: _jsx(ChartTip, {}), cursor: { fill: "#f1f5f9" } }), _jsx(Bar, { dataKey: "runs", name: "Runs", radius: [0, 4, 4, 0], children: agents.map((a) => (_jsx(Cell, { fill: agentColor(a.agent) }, a.agent))) })] }) }) })) : (_jsx("div", { className: "h-48 grid place-items-center text-[13.5px] text-ink-muted", children: "No agent runs recorded yet." }))] })] }), _jsxs("div", { className: "grid gap-6 lg:grid-cols-2", children: [_jsx(Section, { title: "MCP tool reliability", description: "Invocation counts, errors, and average latency.", children: _jsx(Table, { compact: true, head: [
                                "Tool",
                                { label: "Calls", num: true },
                                { label: "Errors", num: true },
                                { label: "Error rate", num: true },
                                { label: "Avg latency", num: true },
                            ], rows: m.tools.map((t) => [
                                _jsx("code", { className: "text-[12.5px] font-medium text-ink", children: t.tool }, "t"),
                                fmtNum(t.calls),
                                fmtNum(t.errors),
                                _jsxs("div", { className: "inline-flex items-center justify-end gap-2", children: [_jsx("div", { className: "w-14 h-1.5 rounded-full bg-slate-100 overflow-hidden", children: _jsx("div", { className: `h-full rounded-full ${t.error_rate > 0.05 ? "bg-bad" : "bg-good"}`, style: { width: `${Math.min(100, t.error_rate * 100)}%` } }) }), _jsxs("span", { className: t.error_rate > 0.05 ? "text-bad-ink font-semibold" : "text-ink-secondary", children: [(t.error_rate * 100).toFixed(1), "%"] })] }, "e"),
                                fmtMs(t.avg_latency_ms),
                            ]), empty: "No MCP tool calls recorded yet." }) }), _jsx(Section, { title: "Guardrail activity", description: "Triggered rules across input, agent, tool, and output layers.", children: _jsx(Table, { compact: true, head: ["Layer", "Rule", "Action", { label: "Count", num: true }], rows: m.guardrails.map((g) => [
                                humanize(g.layer),
                                humanize(g.rule),
                                _jsx(Status, { value: g.action }, "a"),
                                fmtNum(g.count),
                            ]), empty: "No guardrails triggered in this window." }) })] }), _jsxs("div", { className: "grid gap-6 lg:grid-cols-2", children: [_jsx(Section, { title: "Model usage & spend", description: "Unpriced models in MODEL_PRICES report $0 rather than guessing.", children: _jsx(Table, { compact: true, head: [
                                "Model",
                                { label: "Calls", num: true },
                                { label: "In", num: true },
                                { label: "Out", num: true },
                                { label: "Cost", num: true },
                                { label: "Fallbacks", num: true },
                            ], rows: m.models.map((x) => [
                                _jsx("code", { className: "text-[12px] font-medium text-ink", children: x.model }, "m"),
                                fmtNum(x.calls),
                                fmtNum(x.tokens_in),
                                fmtNum(x.tokens_out),
                                fmtUsd(x.cost_usd),
                                x.fallbacks ? (_jsx("span", { className: "text-signal-ink font-medium", children: fmtNum(x.fallbacks) })) : ("0"),
                            ]), empty: "No LLM calls recorded yet." }) }), _jsx(Section, { title: "Latest security evaluation", description: "Deterministic suite executed without an LLM.", children: sec ? (_jsx(Table, { compact: true, head: ["Metric", { label: "Score", num: true }], rows: Object.entries(sec).map(([k, v]) => {
                                const isRate = k.endsWith("_rate") || k.endsWith("_accuracy");
                                return [
                                    humanize(k),
                                    v == null ? ("–") : isRate ? (_jsxs("div", { className: "inline-flex items-center justify-end gap-2", children: [_jsx("div", { className: "w-16 h-1.5 rounded-full bg-slate-100 overflow-hidden", children: _jsx("div", { className: `h-full rounded-full ${v >= 0.9 ? "bg-good" : "bg-signal"}`, style: { width: `${Math.min(100, v * 100)}%` } }) }), _jsxs("span", { className: "font-semibold text-ink", children: [(v * 100).toFixed(1), "%"] })] }, "r")) : (_jsx("span", { className: "font-semibold text-ink", children: String(v) })),
                                ];
                            }) })) : (_jsxs(Panel, { className: "p-5 text-[13.5px] text-ink-muted", children: ["No evaluation run persisted yet. Run", " ", _jsx("code", { className: "px-1.5 py-0.5 rounded bg-surface-subtle border border-border text-ink", children: "agenthive-eval run --suite security" }), "."] })) })] })] }));
}
