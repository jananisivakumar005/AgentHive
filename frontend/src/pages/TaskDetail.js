import { Fragment as _Fragment, jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { IconActivity, IconArrowLeft, IconCheck, IconDownload, IconStop, } from "../components/Icons";
import { RunTimeline } from "../components/RunTimeline";
import { Button, ErrorNote, MetricStrip, Notice, Panel, Section, SkeletonStrip, SkeletonTable, Status, Table, fmtMs, fmtNum, fmtTime, fmtUsd, humanize, } from "../components/ui";
import { ARM_LABEL, agentColor, agentLabel } from "../lib/agents";
import { api, download } from "../lib/api";
import { streamEvents } from "../lib/sse";
const TERMINAL = ["succeeded", "partial", "failed", "cancelled"];
function describe(e) {
    const d = e.data;
    switch (e.type) {
        case "plan":
            return "Execution plan generated and validated";
        case "routing":
            return `Strategy selected: ${d.arm} (${d.mode} mode)`;
        case "subtask_started":
            return `${agentLabel(String(d.agent))} started ${d.subtask}${Number(d.attempt) > 1 ? ` (attempt ${d.attempt})` : ""}: ${d.description}`;
        case "tool_call":
            return `${agentLabel(String(d.agent))} invoked ${d.tool}${d.note ? ` — ${d.note}` : ""}`;
        case "tool_result":
            return `${d.tool} ${d.ok ? `returned evidence ${d.evidence_id ?? ""}` : `failed: ${d.error}`} (${fmtMs(Number(d.latency_ms))})`;
        case "critic":
            return `Critic ${d.decision === "approve" ? "approved" : d.decision === "revise" ? "requested revision for" : String(d.decision)} ${d.subtask}${d.failed_checks?.length ? ` · failed: ${d.failed_checks.join(", ")}` : ""}`;
        case "approval_requested":
            return `Approval required: ${d.justification}`;
        case "completed":
            return `Execution finished: ${d.outcome}`;
        case "error":
            return `Error in ${d.node}: ${d.code}`;
        case "status":
            return `Status changed to ${d.status}`;
        default:
            return e.type.replaceAll("_", " ");
    }
}
function useLiveEvents(id, enabled, onDone) {
    const [events, setEvents] = useState([]);
    useEffect(() => {
        if (!enabled)
            return;
        const ctrl = new AbortController();
        setEvents([]);
        streamEvents(`/tasks/${id}/events`, (ev) => {
            if (ev.event === "ping")
                return;
            const parsed = JSON.parse(ev.data);
            setEvents((xs) => [...xs, { ...parsed, id: ev.id }]);
            if (["completed", "critic", "status", "approval_requested"].includes(ev.event))
                onDone();
        }, ctrl.signal);
        return () => ctrl.abort();
    }, [id, enabled]); // eslint-disable-line react-hooks/exhaustive-deps
    return events;
}
/** Compact multi-stage execution progress bar derived strictly from real task/trace state. */
function WorkflowStepper({ task, trace, }) {
    const hasPlan = task.subtasks.length > 0;
    const anySubtaskStarted = task.subtasks.some((s) => s.status !== "pending");
    const allSubtasksDone = hasPlan && task.subtasks.every((s) => ["succeeded", "skipped", "failed"].includes(s.status));
    const criticRan = (trace?.agent_runs ?? []).some((r) => r.agent === "critic");
    const reportRan = !!task.final_result?.report_id || (trace?.agent_runs ?? []).some((r) => r.agent === "report");
    const waiting = task.status === "awaiting_approval";
    const failed = task.status === "failed";
    const cancelled = task.status === "cancelled";
    const done = task.status === "succeeded" || task.status === "partial";
    const steps = [
        { label: "Queued", state: task.status === "queued" ? "active" : "done" },
        {
            label: "Planning",
            state: hasPlan ? "done" : task.status === "running" ? "active" : failed || cancelled ? "fail" : "pending",
        },
        {
            label: "Specialists",
            state: allSubtasksDone ? "done" : anySubtaskStarted ? "active" : "pending",
        },
        {
            label: "Critic",
            state: reportRan || done ? (criticRan ? "done" : "pending") : criticRan ? "active" : "pending",
        },
        {
            label: "Report",
            state: task.final_result?.report_id ? "done" : reportRan ? "active" : "pending",
        },
        {
            label: waiting ? "Approval" : failed ? "Failed" : cancelled ? "Cancelled" : "Complete",
            state: waiting ? "wait" : failed ? "fail" : done ? "done" : "pending",
        },
    ];
    return (_jsx("ol", { "aria-label": "Workflow progress", className: "grid grid-cols-3 sm:grid-cols-6 gap-2 bg-surface border border-border rounded-lg p-3", children: steps.map((s, i) => {
            const dot = {
                done: "bg-good text-white border-good",
                active: "bg-busy text-white border-busy breathe",
                wait: "bg-signal text-white border-signal",
                fail: "bg-bad text-white border-bad",
                pending: "bg-surface-subtle text-ink-muted border-border-strong",
            }[s.state];
            const bar = {
                done: "bg-good",
                active: "bg-busy",
                wait: "bg-signal",
                fail: "bg-bad",
                pending: "bg-border",
            }[s.state];
            return (_jsxs("li", { className: "min-w-0", children: [_jsx("div", { className: `h-1 rounded-full mb-2 ${bar}`, "aria-hidden": true }), _jsxs("div", { className: "flex items-center gap-1.5", children: [_jsx("span", { className: `size-4 rounded-full border text-[10px] font-bold inline-grid place-items-center shrink-0 ${dot}`, "aria-hidden": true, children: s.state === "done" ? _jsx(IconCheck, { className: "size-2.5" }) : i + 1 }), _jsx("span", { className: `text-[12px] font-medium truncate ${s.state === "pending" ? "text-ink-muted" : "text-ink"}`, children: s.label })] })] }, s.label));
        }) }));
}
export default function TaskDetail() {
    const { id = "" } = useParams();
    const qc = useQueryClient();
    const loc = useLocation();
    const warnings = loc.state?.warnings ?? [];
    const [tab, setTab] = useState("evidence");
    const [rating, setRating] = useState(0);
    const task = useQuery({ queryKey: ["task", id], queryFn: () => api(`/tasks/${id}`) });
    const done = task.data ? TERMINAL.includes(task.data.status) : false;
    const trace = useQuery({
        queryKey: ["trace", id],
        queryFn: () => api(`/tasks/${id}/trace`),
        refetchInterval: done ? false : 4000,
    });
    const refreshAll = () => {
        qc.invalidateQueries({ queryKey: ["task", id] });
        qc.invalidateQueries({ queryKey: ["trace", id] });
    };
    const events = useLiveEvents(id, !!task.data, refreshAll);
    const hasReport = !!task.data?.final_result?.report_id;
    const report = useQuery({
        queryKey: ["report", id],
        enabled: hasReport,
        queryFn: () => api(`/tasks/${id}/report?format=html`),
    });
    const cancel = useMutation({
        mutationFn: () => api(`/tasks/${id}/cancel`, { method: "POST" }),
        onSuccess: refreshAll,
    });
    const feedback = useMutation({
        mutationFn: (r) => api(`/tasks/${id}/feedback`, { method: "POST", body: JSON.stringify({ rating: r }) }),
    });
    if (task.error)
        return _jsx(ErrorNote, { error: task.error });
    const t = task.data;
    if (!t) {
        return (_jsxs("div", { className: "space-y-6", children: [_jsx(SkeletonStrip, { count: 5 }), _jsx(SkeletonTable, { rows: 5 })] }));
    }
    const tr = trace.data;
    const tokens = (tr?.llm_calls ?? []).reduce((a, c) => a + c.tokens_in + c.tokens_out, 0);
    const duration = t.started_at && t.completed_at
        ? new Date(t.completed_at).getTime() - new Date(t.started_at).getTime()
        : null;
    const arm = t.final_result?.arm;
    const violations = t.final_result?.violations ?? [];
    const tabs = [
        { key: "evidence", label: "Evidence", count: tr?.evidence.length },
        { key: "runs", label: "Agent runs", count: tr?.agent_runs.length },
        { key: "tools", label: "Tool calls", count: tr?.tool_calls.length },
        { key: "models", label: "Model calls", count: tr?.llm_calls.length },
        { key: "guardrails", label: "Guardrails", count: tr?.guardrail_events.length },
    ];
    return (_jsxs("div", { className: "space-y-6", children: [_jsxs("div", { className: "pb-5 border-b border-border", children: [_jsxs(Link, { to: "/tasks", className: "inline-flex items-center gap-1.5 text-[13px] font-medium text-ink-muted hover:text-ink transition-colors mb-3", children: [_jsx(IconArrowLeft, { className: "size-3.5" }), "Back to tasks"] }), _jsxs("div", { className: "flex flex-col lg:flex-row lg:items-start justify-between gap-4", children: [_jsxs("div", { className: "min-w-0 max-w-3xl", children: [_jsxs("div", { className: "flex flex-wrap items-center gap-2.5 mb-2", children: [_jsx(Status, { value: t.status }), _jsxs("span", { className: "tnum text-[12px] text-ink-muted", children: ["ID ", t.id.slice(0, 8)] }), _jsxs("span", { className: "text-[12px] text-ink-muted", children: ["\u00B7 Submitted ", fmtTime(t.created_at)] })] }), _jsx("h1", { className: "text-[1.45rem] sm:text-[1.6rem] leading-[1.25] font-[700] tracking-[-0.02em] text-ink", children: t.objective })] }), _jsxs("div", { className: "flex flex-wrap items-center gap-2 shrink-0", children: [!done && (_jsxs(Button, { variant: "danger", size: "sm", disabled: cancel.isPending || t.status === "cancelling", onClick: () => cancel.mutate(), children: [_jsx(IconStop, { className: "size-3.5" }), t.status === "cancelling" ? "Cancelling…" : "Cancel task"] })), hasReport && (_jsxs(_Fragment, { children: [_jsxs(Button, { variant: "quiet", size: "sm", onClick: () => download(`/tasks/${id}/report?format=md`, `report-${id}.md`), children: [_jsx(IconDownload, { className: "size-3.5" }), "Markdown"] }), _jsxs(Button, { variant: "primary", size: "sm", onClick: () => download(`/tasks/${id}/report?format=pdf`, `report-${id}.pdf`), children: [_jsx(IconDownload, { className: "size-3.5" }), "Export PDF"] })] }))] })] })] }), _jsxs("div", { className: "space-y-2.5 empty:hidden", children: [warnings.map((w) => (_jsx(Notice, { children: w }, w))), t.status === "awaiting_approval" && (_jsxs(Notice, { tone: "wait", children: [_jsx("strong", { children: "Action paused for human review." }), " An agent requested external delivery.", " ", _jsx(Link, { className: "underline underline-offset-2 font-semibold", to: "/approvals", children: "Review on Approvals" }), "."] })), t.error && _jsx(ErrorNote, { error: `${t.error.code}: ${t.error.message}` })] }), _jsx(WorkflowStepper, { task: t, trace: tr }), _jsx(MetricStrip, { items: [
                    { label: "Category", value: humanize(t.task_category) },
                    {
                        label: "Strategy",
                        value: arm ? arm.charAt(0).toUpperCase() + arm.slice(1) : "–",
                        sub: arm ? ARM_LABEL[arm]?.split(": ")[1] : "Pending router",
                    },
                    { label: "Tokens", value: fmtNum(tokens), sub: `${tr?.llm_calls.length ?? 0} model calls` },
                    { label: "Cost", value: fmtUsd(t.est_cost_usd) },
                    {
                        label: "Duration",
                        value: fmtMs(duration),
                        sub: `${tr?.tool_calls.length ?? 0} tool calls`,
                    },
                ] }), _jsx(Section, { title: "Execution timeline", description: "Every agent run and MCP tool invocation plotted from the recorded trace.", aside: tr ? (_jsxs("span", { className: "tnum", children: [tr.agent_runs.length, " runs \u00B7 ", tr.tool_calls.length, " tool calls"] })) : undefined, children: _jsx(Panel, { className: "p-5", children: tr ? _jsx(RunTimeline, { trace: tr, live: !done }) : _jsx(SkeletonTable, { rows: 3 }) }) }), _jsxs("div", { className: "grid gap-6 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]", children: [_jsxs("section", { className: "min-w-0", children: [_jsxs("div", { className: "flex items-baseline justify-between mb-3", children: [_jsx("h2", { className: "text-[0.98rem] font-[650] text-ink", children: "Execution plan" }), t.subtasks.length > 0 && (_jsxs("span", { className: "text-[12.5px] text-ink-muted tnum", children: [t.subtasks.filter((s) => s.status === "succeeded").length, " of ", t.subtasks.length, " done"] }))] }), _jsx(Panel, { className: "divide-y divide-rule-soft", children: t.subtasks.length ? (t.subtasks.map((s) => (_jsxs("div", { className: "p-4 flex items-start gap-3", children: [_jsx("span", { className: "tnum text-[11.5px] font-semibold px-1.5 py-0.5 rounded bg-surface-subtle border border-border text-ink-secondary shrink-0 mt-0.5", children: s.key }), _jsxs("div", { className: "min-w-0 flex-1", children: [_jsxs("div", { className: "flex flex-wrap items-center gap-2 text-[12px] text-ink-muted mb-1", children: [_jsx("span", { className: "size-2 rounded-[2px] shrink-0", style: { background: agentColor(s.agent) } }), _jsx("span", { className: "font-semibold text-ink-secondary", children: agentLabel(s.agent) }), s.attempts > 1 && _jsxs("span", { children: ["\u00B7 ", s.attempts, " attempts"] }), s.optional && (_jsx("span", { className: "px-1.5 py-0.2 rounded bg-surface-subtle border border-border text-[11px]", children: "optional" })), s.depends_on.length > 0 && (_jsxs("span", { children: ["\u00B7 waits for ", s.depends_on.join(", ")] }))] }), _jsx("p", { className: "text-[13.5px] text-ink leading-snug", children: s.description })] }), _jsx("div", { className: "shrink-0", children: _jsx(Status, { value: s.status }) })] }, s.key)))) : (_jsx("div", { className: "p-6 text-[13.5px] text-ink-muted text-center", children: done ? "No plan was produced for this task." : "The supervisor is drafting the execution plan…" })) })] }), _jsxs("section", { className: "min-w-0", children: [_jsxs("div", { className: "flex items-center justify-between mb-3", children: [_jsxs("h2", { className: "text-[0.98rem] font-[650] text-ink inline-flex items-center gap-2", children: [_jsx(IconActivity, { className: "size-4 text-accent" }), "Live activity"] }), !done && (_jsxs("span", { className: "inline-flex items-center gap-1.5 text-[12px] font-medium text-busy-ink bg-busy-wash border border-busy-border px-2 py-0.5 rounded-full", children: [_jsx("span", { className: "size-1.5 rounded-full bg-busy breathe" }), "Streaming"] }))] }), _jsx(Panel, { className: "p-4", children: _jsxs("ol", { className: "text-[13px] max-h-[26rem] overflow-y-auto thin-scroll space-y-2.5 pr-1", "aria-live": "polite", children: [events.map((e, i) => (_jsxs("li", { className: "grid grid-cols-[4.25rem_minmax(0,1fr)] gap-2.5 items-start", children: [_jsx("time", { className: "text-ink-muted tnum text-[11.5px] pt-0.5", children: new Date(e.ts).toLocaleTimeString([], {
                                                        hourCycle: "h23",
                                                        hour: "2-digit",
                                                        minute: "2-digit",
                                                        second: "2-digit",
                                                    }) }), _jsx("span", { className: e.type === "error"
                                                        ? "text-bad-ink font-medium"
                                                        : e.type === "approval_requested"
                                                            ? "text-signal-ink font-medium"
                                                            : "text-ink-secondary", children: describe(e) })] }, e.id ?? i))), !events.length && (_jsx("li", { className: "text-ink-muted py-4 text-center", children: done
                                                ? "Execution finished. Full history is available in the timeline and audit tabs below."
                                                : "Waiting for the next streamed event…" }))] }) })] })] }), hasReport && (_jsxs(Section, { title: "Report", description: "Generated from validated findings with numbers mechanically resolved from stored evidence.", aside: _jsxs("div", { className: "flex items-center gap-2", children: [_jsxs(Button, { variant: "quiet", size: "sm", onClick: () => download(`/tasks/${id}/report?format=md`, `report-${id}.md`), children: [_jsx(IconDownload, { className: "size-3.5" }), "Markdown"] }), _jsxs(Button, { variant: "quiet", size: "sm", onClick: () => download(`/tasks/${id}/report?format=pdf`, `report-${id}.pdf`), children: [_jsx(IconDownload, { className: "size-3.5" }), "PDF"] })] }), children: [violations.length > 0 && (_jsx("div", { className: "mb-4", children: _jsxs(Notice, { children: [violations.length === 1 ? "One figure" : `${violations.length} figures`, " could not be matched to recorded evidence and ", violations.length === 1 ? "was" : "were", " ", "replaced with ", _jsx("code", { children: "[unverified]" }), "."] }) })), _jsx("div", { className: "bg-surface border border-border rounded-xl px-6 py-8 sm:px-12 sm:py-11 max-w-[920px] shadow-[0_1px_2px_rgba(15,23,42,0.04),0_18px_40px_-24px_rgba(15,23,42,0.16)]", children: _jsx("article", { className: "report", dangerouslySetInnerHTML: { __html: report.data ?? "" } }) }), _jsxs("div", { className: "mt-5 flex flex-wrap items-center gap-3 text-[13.5px]", children: [_jsx("span", { id: "rate-label", className: "font-medium text-ink", children: "Rate report usefulness:" }), _jsx("div", { role: "radiogroup", "aria-labelledby": "rate-label", className: "flex gap-1.5", children: [1, 2, 3, 4, 5].map((n) => (_jsx("button", { type: "button", role: "radio", "aria-checked": rating === n, "aria-label": `${n} of 5`, className: `size-9 rounded-md border tnum text-[13.5px] font-semibold transition-colors cursor-pointer ${rating >= n
                                        ? "bg-navy-900 text-white border-navy-900"
                                        : "bg-surface border-border-strong text-ink-secondary hover:border-ink hover:text-ink"}`, onClick: () => {
                                        setRating(n);
                                        feedback.mutate(n);
                                    }, children: n }, n))) }), feedback.isSuccess && (_jsx("span", { className: "text-good-ink font-medium", children: "Saved \u2014 included in routing reward history." })), _jsx(ErrorNote, { error: feedback.error })] })] })), _jsxs(Section, { title: "Audit records", description: "Structured trace data persisted per execution. Model chain-of-thought reasoning is never stored.", children: [_jsx("div", { role: "tablist", "aria-label": "Audit records", className: "flex flex-wrap gap-1 border-b border-border mb-4", children: tabs.map((item) => {
                            const active = tab === item.key;
                            return (_jsxs("button", { type: "button", role: "tab", "aria-selected": active, onClick: () => setTab(item.key), className: `relative inline-flex items-center gap-1.5 px-3.5 py-2.5 text-[13px] font-medium transition-colors cursor-pointer ${active
                                    ? "text-ink after:absolute after:inset-x-0 after:bottom-0 after:h-[2px] after:bg-accent"
                                    : "text-ink-muted hover:text-ink"}`, children: [item.label, _jsx("span", { className: `tnum text-[11px] px-1.5 py-0.5 rounded-full ${active
                                            ? "bg-accent-wash text-accent-hover border border-accent-border"
                                            : "bg-surface-subtle text-ink-muted border border-border"}`, children: item.count ?? "–" })] }, item.key));
                        }) }), tab === "evidence" && (_jsx(Table, { compact: true, head: ["ID", "Kind", "Source reference", "Trust level"], rows: (tr?.evidence ?? []).map((e) => [
                            _jsx("code", { className: "text-[12px] bg-surface-subtle px-1.5 py-0.5 rounded border border-border tnum", children: e.id }, "i"),
                            humanize(e.kind),
                            _jsx("span", { className: "break-all text-ink-secondary", children: e.source_ref }, "s"),
                            e.untrusted ? (_jsx("span", { className: "inline-flex items-center px-2 py-0.5 rounded bg-signal-wash border border-signal-border text-signal-ink text-[11.5px] font-medium whitespace-nowrap", children: "External (untrusted)" })) : (_jsx("span", { className: "inline-flex items-center px-2 py-0.5 rounded bg-good-wash border border-good-border text-good-ink text-[11.5px] font-medium whitespace-nowrap", children: "Internal" })),
                        ]), empty: "No evidence records captured yet." })), tab === "runs" && (_jsx(Table, { compact: true, head: ["Agent", "Subtask", { label: "Attempt", num: true }, "Status", "Summary", { label: "Started", num: true }], rows: (tr?.agent_runs ?? []).map((r) => [
                            _jsxs("span", { className: "inline-flex items-center gap-2 font-medium whitespace-nowrap", children: [_jsx("span", { className: "size-2 rounded-[2px]", style: { background: agentColor(r.agent) } }), agentLabel(r.agent)] }, "a"),
                            r.subtask ?? "–",
                            r.attempt,
                            _jsx(Status, { value: r.status }, "s"),
                            _jsx("span", { className: "text-ink-secondary max-w-[46ch] block", children: r.summary ?? "" }, "m"),
                            _jsx("span", { className: "text-ink-muted", children: fmtTime(r.started_at) }, "t"),
                        ]), empty: "No agent runs recorded yet." })), tab === "tools" && (_jsx(Table, { compact: true, head: ["MCP server", "Tool", "Status", { label: "Latency", num: true }], rows: (tr?.tool_calls ?? []).map((c) => [
                            _jsxs("code", { className: "text-[12px] text-ink-secondary", children: ["mcp-", c.server] }, "sv"),
                            _jsx("span", { className: "font-medium text-ink", children: c.tool }, "tl"),
                            _jsxs("span", { className: "inline-flex items-center gap-2", children: [_jsx(Status, { value: c.status }), c.error_code && (_jsx("code", { className: "text-[11.5px] text-bad-ink", children: c.error_code }))] }, "s"),
                            fmtMs(c.latency_ms),
                        ]), empty: "No MCP tool calls recorded yet." })), tab === "models" && (_jsx(Table, { compact: true, head: [
                            "Model",
                            { label: "Tokens in", num: true },
                            { label: "Tokens out", num: true },
                            { label: "Cost", num: true },
                            { label: "Latency", num: true },
                            "Fallback",
                        ], rows: (tr?.llm_calls ?? []).map((c) => [
                            _jsx("code", { className: "text-[12.5px] font-medium text-ink", children: c.model }, "m"),
                            fmtNum(c.tokens_in),
                            fmtNum(c.tokens_out),
                            fmtUsd(c.cost_usd),
                            fmtMs(c.latency_ms),
                            c.fallback_used ? (_jsx("span", { className: "text-signal-ink font-medium", children: "Yes" })) : (_jsx("span", { className: "text-ink-muted", children: "No" })),
                        ]), empty: "No model calls recorded yet." })), tab === "guardrails" && (_jsx(Table, { compact: true, head: ["Layer", "Rule", "Action", { label: "Recorded", num: true }], rows: (tr?.guardrail_events ?? []).map((g) => [
                            humanize(g.layer),
                            humanize(g.rule),
                            _jsx(Status, { value: g.action }, "a"),
                            _jsx("span", { className: "text-ink-muted", children: fmtTime(g.created_at) }, "t"),
                        ]), empty: "No guardrail events were triggered during this execution." }))] })] }));
}
