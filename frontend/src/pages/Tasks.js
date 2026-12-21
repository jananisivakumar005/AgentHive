import { Fragment as _Fragment, jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { IconPlus, IconSearch, IconTasks } from "../components/Icons";
import { Empty, ErrorNote, MetricStrip, PageHeader, SkeletonStrip, SkeletonTable, Status, Table, fmtNum, fmtTime, fmtUsd, humanize, statusLabel, } from "../components/ui";
import { api } from "../lib/api";
const FILTERS = ["all", "running", "awaiting_approval", "succeeded", "partial", "failed"];
const LIVE = ["queued", "running", "cancelling"];
export default function Tasks() {
    const [filter, setFilter] = useState("all");
    const [search, setSearch] = useState("");
    const q = useQuery({
        queryKey: ["tasks"],
        queryFn: () => api("/tasks?limit=50"),
        refetchInterval: 5000,
    });
    const items = q.data?.items ?? [];
    const stats = useMemo(() => {
        const live = items.filter((t) => LIVE.includes(t.status)).length;
        const waiting = items.filter((t) => t.status === "awaiting_approval").length;
        const succeeded = items.filter((t) => t.status === "succeeded").length;
        const failed = items.filter((t) => t.status === "failed").length;
        const finished = items.filter((t) => ["succeeded", "partial", "failed", "cancelled"].includes(t.status)).length;
        const cost = items.reduce((acc, t) => acc + Number(t.est_cost_usd || 0), 0);
        const rate = finished ? Math.round((succeeded / finished) * 100) : null;
        return { live, waiting, succeeded, failed, finished, cost, rate };
    }, [items]);
    const counts = useMemo(() => {
        const m = {
            all: items.length,
            running: stats.live,
            awaiting_approval: stats.waiting,
            succeeded: stats.succeeded,
            partial: items.filter((t) => t.status === "partial").length,
            failed: stats.failed,
        };
        return m;
    }, [items, stats]);
    const shown = useMemo(() => {
        const needle = search.trim().toLowerCase();
        return items.filter((t) => {
            const matchStatus = filter === "all" ||
                (filter === "running" ? LIVE.includes(t.status) : t.status === filter);
            const matchQuery = !needle ||
                t.objective.toLowerCase().includes(needle) ||
                (t.task_category ?? "").toLowerCase().includes(needle);
            return matchStatus && matchQuery;
        });
    }, [items, filter, search]);
    const lede = !items.length
        ? "Submit a business question to orchestrate database, file, and research agents."
        : [
            stats.live && `${stats.live} in progress`,
            stats.waiting && `${stats.waiting} awaiting approval`,
        ]
            .filter(Boolean)
            .join(" · ") || `${items.length} recent ${items.length === 1 ? "task" : "tasks"} recorded.`;
    return (_jsxs(_Fragment, { children: [_jsx(PageHeader, { eyebrow: "Operations", title: "Tasks", lede: lede, actions: _jsxs(Link, { to: "/tasks/new", className: "inline-flex items-center gap-1.5 h-9 px-3.5 rounded-md bg-navy-900 text-white text-[13.5px] font-medium hover:bg-navy-800 transition-colors", children: [_jsx(IconPlus, { className: "size-4" }), "New task"] }) }), _jsx("div", { className: "mb-5", children: _jsx(ErrorNote, { error: q.error }) }), q.isLoading ? (_jsxs("div", { className: "space-y-6", children: [_jsx(SkeletonStrip, { count: 5 }), _jsx(SkeletonTable, { rows: 6 })] })) : (_jsxs("div", { className: "space-y-6", children: [items.length > 0 && (_jsx(MetricStrip, { items: [
                            { label: "Total shown", value: fmtNum(items.length), sub: "Latest 50 executions" },
                            {
                                label: "In progress",
                                value: fmtNum(stats.live),
                                accent: stats.live > 0 ? "accent" : "default",
                                sub: stats.live > 0 ? "Running or queued" : "Idle",
                            },
                            {
                                label: "Pending approval",
                                value: fmtNum(stats.waiting),
                                accent: stats.waiting > 0 ? "wait" : "default",
                                sub: stats.waiting > 0 ? "Needs your decision" : "All clear",
                            },
                            {
                                label: "Success rate",
                                value: stats.rate != null ? `${stats.rate}%` : "–",
                                accent: stats.rate != null && stats.rate >= 80 ? "good" : "default",
                                sub: `${stats.succeeded} of ${stats.finished} finished`,
                            },
                            {
                                label: "Total spend",
                                value: fmtUsd(stats.cost),
                                sub: `${fmtNum(items.reduce((a, t) => a + t.tokens_in + t.tokens_out, 0))} tokens`,
                            },
                        ] })), items.length > 0 && (_jsxs("div", { className: "flex flex-col md:flex-row md:items-center justify-between gap-3", children: [_jsx("div", { role: "group", "aria-label": "Filter by status", className: "flex flex-wrap gap-1.5", children: FILTERS.map((f) => {
                                    const active = filter === f;
                                    const count = counts[f] ?? 0;
                                    return (_jsxs("button", { type: "button", onClick: () => setFilter(f), "aria-pressed": active, className: `inline-flex items-center gap-1.5 h-8 px-3 rounded-md text-[13px] font-medium border transition-colors cursor-pointer ${active
                                            ? "bg-navy-900 text-white border-navy-900"
                                            : "bg-surface border-border text-ink-secondary hover:text-ink hover:border-border-strong"}`, children: [_jsx("span", { children: f === "all" ? "All" : f === "running" ? "In progress" : statusLabel(f) }), _jsx("span", { className: `tnum text-[11.5px] px-1.5 rounded ${active ? "bg-white/15 text-slate-200" : "bg-surface-subtle text-ink-muted"}`, children: count })] }, f));
                                }) }), _jsxs("div", { className: "relative w-full md:w-64", children: [_jsx(IconSearch, { className: "size-3.5 text-ink-muted absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" }), _jsx("input", { type: "search", value: search, onChange: (e) => setSearch(e.target.value), placeholder: "Search objectives\u2026", "aria-label": "Search tasks", className: "w-full h-8 pl-8 pr-3 rounded-md border border-border-strong bg-surface text-[13px] text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/15" })] })] })), _jsx("div", { className: "md:hidden", children: !shown.length ? (_jsx(Empty, { icon: _jsx(IconTasks, { className: "size-5" }), title: items.length ? "No matching tasks" : "No tasks yet", action: !items.length && (_jsxs(Link, { to: "/tasks/new", className: "inline-flex items-center gap-1.5 h-9 px-3.5 rounded-md bg-navy-900 text-white text-[13.5px] font-medium", children: [_jsx(IconPlus, { className: "size-4" }), "Create first task"] })), children: items.length
                                ? "Try clearing your search or status filter."
                                : "Describe a business question and AgentHive will plan and run specialist agents." })) : (_jsx("ul", { className: "bg-surface border border-border rounded-lg divide-y divide-rule-soft", children: shown.map((t) => (_jsxs("li", { className: "p-4 hover:bg-surface-subtle transition-colors", children: [_jsx(Link, { to: `/tasks/${t.id}`, className: "font-medium text-[14px] text-ink line-clamp-2 hover:text-accent-hover", children: t.objective }), _jsxs("div", { className: "mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[12.5px] text-ink-muted", children: [_jsx(Status, { value: t.status }), _jsx("span", { className: "tnum", children: fmtUsd(t.est_cost_usd) }), _jsx("span", { children: fmtTime(t.created_at) })] })] }, t.id))) })) }), _jsx("div", { className: "hidden md:block", children: _jsx(Table, { head: [
                                "Objective",
                                "Status",
                                "Category",
                                { label: "Tokens", num: true },
                                { label: "Cost", num: true },
                                { label: "Submitted", num: true },
                            ], rows: shown.map((t) => [
                                _jsx(Link, { to: `/tasks/${t.id}`, className: "font-medium text-ink line-clamp-2 max-w-[58ch] hover:text-accent-hover transition-colors", children: t.objective }, t.id),
                                _jsx(Status, { value: t.status }, "s"),
                                _jsx("span", { className: "inline-flex items-center px-2 py-0.5 rounded bg-surface-subtle border border-border text-[12px] text-ink-secondary whitespace-nowrap", children: humanize(t.task_category) }, "c"),
                                fmtNum(t.tokens_in + t.tokens_out),
                                fmtUsd(t.est_cost_usd),
                                _jsx("span", { className: "text-ink-muted", children: fmtTime(t.created_at) }, "d"),
                            ]), empty: _jsx(Empty, { icon: _jsx(IconTasks, { className: "size-5" }), title: items.length ? "No matching tasks" : "No tasks yet", action: !items.length && (_jsxs(Link, { to: "/tasks/new", className: "inline-flex items-center gap-1.5 h-9 px-3.5 rounded-md bg-navy-900 text-white text-[13.5px] font-medium hover:bg-navy-800", children: [_jsx(IconPlus, { className: "size-4" }), "Create first task"] })), children: items.length
                                    ? "Try clearing your search or choosing another status filter."
                                    : "Describe a business question and the supervisor will plan and dispatch specialist agents." }) }) })] }))] }));
}
