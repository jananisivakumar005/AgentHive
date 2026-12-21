import { Fragment as _Fragment, jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { IconAlertTriangle, IconDatabase, IconSearch, IconTrash, } from "../components/Icons";
import { Button, Empty, ErrorNote, MetricStrip, PageHeader, Panel, Section, SkeletonTable, fmtTime, humanize, } from "../components/ui";
import { api } from "../lib/api";
export default function Memory() {
    const qc = useQueryClient();
    const [confirming, setConfirming] = useState(false);
    const [search, setSearch] = useState("");
    const q = useQuery({ queryKey: ["memory"], queryFn: () => api("/memory") });
    const del = useMutation({
        mutationFn: (id) => api(`/memory/${id}`, { method: "DELETE" }),
        onSuccess: () => qc.invalidateQueries({ queryKey: ["memory"] }),
    });
    const erase = useMutation({
        mutationFn: () => api("/me/data", { method: "DELETE" }),
        onSuccess: () => {
            setConfirming(false);
            qc.invalidateQueries();
        },
    });
    const items = q.data ?? [];
    const filtered = useMemo(() => {
        const needle = search.trim().toLowerCase();
        if (!needle)
            return items;
        return items.filter((m) => m.text.toLowerCase().includes(needle));
    }, [items, search]);
    const expiringSoon = items.filter((m) => {
        if (!m.expires_at)
            return false;
        return new Date(m.expires_at).getTime() - Date.now() < 14 * 86400 * 1000;
    }).length;
    return (_jsxs(_Fragment, { children: [_jsx(PageHeader, { eyebrow: "Privacy & context", title: "Memory", lede: "After a task succeeds, a compact PII-redacted summary is indexed for your user scope only. The supervisor recalls similar summaries when planning future tasks." }), _jsx("div", { className: "mb-5", children: _jsx(ErrorNote, { error: q.error ?? del.error ?? erase.error }) }), q.isLoading ? (_jsx(SkeletonTable, { rows: 4 })) : (_jsxs("div", { className: "space-y-6", children: [_jsx(MetricStrip, { items: [
                            { label: "Stored summaries", value: items.length },
                            { label: "Scope", value: "User-isolated", sub: "Enforced in DB & Qdrant" },
                            {
                                label: "Expiring (<14d)",
                                value: expiringSoon,
                                accent: expiringSoon ? "wait" : "default",
                            },
                            { label: "Redaction", value: "Automatic", sub: "High-risk PII excluded" },
                            { label: "Right to erasure", value: "Enabled", sub: "Deletes both stores + disk" },
                        ] }), _jsx(Section, { title: "Stored summaries", description: "Only validated execution objectives and executive summaries are stored \u2014 never raw tool payloads.", aside: items.length > 0 && (_jsxs("div", { className: "relative w-56", children: [_jsx(IconSearch, { className: "size-3.5 text-ink-muted absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" }), _jsx("input", { type: "search", value: search, onChange: (e) => setSearch(e.target.value), placeholder: "Filter summaries\u2026", "aria-label": "Filter memory summaries", className: "w-full h-8 pl-8 pr-3 rounded-md border border-border-strong bg-surface text-[13px] text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/15" })] })), children: filtered.length ? (_jsx("div", { className: "bg-surface border border-border rounded-lg divide-y divide-rule-soft", children: filtered.map((m) => (_jsxs("article", { className: "p-4 sm:p-5 flex flex-col sm:flex-row sm:items-start justify-between gap-4 hover:bg-surface-subtle/60 transition-colors", children: [_jsxs("div", { className: "min-w-0 flex-1", children: [_jsxs("div", { className: "flex flex-wrap items-center gap-2 mb-2", children: [_jsx("span", { className: "inline-flex items-center px-2 py-0.5 rounded bg-accent-wash border border-accent-border text-accent-hover text-[11.5px] font-medium", children: humanize(m.kind) }), _jsxs("span", { className: "text-[12px] text-ink-muted", children: ["Saved ", fmtTime(m.created_at)] }), m.expires_at && (_jsxs("span", { className: "text-[12px] text-ink-muted", children: ["\u00B7 TTL ", fmtTime(m.expires_at)] }))] }), _jsx("p", { className: "whitespace-pre-wrap text-[14px] text-ink leading-relaxed max-w-[78ch]", children: m.text })] }), _jsxs(Button, { variant: "quiet", size: "sm", onClick: () => del.mutate(m.id), disabled: del.isPending, className: "shrink-0 self-start", children: [_jsx(IconTrash, { className: "size-3.5 text-ink-muted" }), "Delete"] })] }, m.id))) })) : (_jsx(Empty, { icon: _jsx(IconDatabase, { className: "size-5" }), title: items.length ? "No matching summaries" : "No stored memory", children: items.length
                                ? "Try clearing your filter query."
                                : "Redacted summaries appear here automatically once your first task completes." })) }), _jsx(Section, { title: "Data erasure", children: _jsxs(Panel, { className: "p-5 border-bad-border bg-bad-wash/40", children: [_jsxs("div", { className: "flex flex-col sm:flex-row sm:items-center justify-between gap-4", children: [_jsxs("div", { className: "flex items-start gap-3", children: [_jsx("div", { className: "size-9 rounded-lg bg-bad-wash border border-bad-border grid place-items-center text-bad shrink-0", children: _jsx(IconAlertTriangle, { className: "size-4" }) }), _jsxs("div", { children: [_jsx("h3", { className: "text-[14.5px] font-[650] text-ink", children: "Erase all personal data" }), _jsx("p", { className: "text-[13px] text-ink-secondary mt-0.5 max-w-[60ch]", children: "Permanently deletes your executions, uploaded files, generated reports, charts, and vector memory entries across PostgreSQL, Qdrant, and disk. Your login account stays intact." })] })] }), _jsx("div", { className: "flex items-center gap-2 shrink-0", children: confirming ? (_jsxs(_Fragment, { children: [_jsx(Button, { variant: "quiet", onClick: () => setConfirming(false), children: "Cancel" }), _jsx(Button, { variant: "danger", disabled: erase.isPending, onClick: () => erase.mutate(), children: erase.isPending ? "Erasing…" : "Confirm permanent erasure" })] })) : (_jsxs(Button, { variant: "danger", onClick: () => setConfirming(true), children: [_jsx(IconTrash, { className: "size-3.5" }), "Erase all my data"] })) })] }), erase.isSuccess && (_jsx("p", { className: "mt-3 text-[13px] text-good-ink font-medium", children: "All of your data has been permanently erased." }))] }) })] }))] }));
}
