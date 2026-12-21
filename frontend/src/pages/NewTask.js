import { Fragment as _Fragment, jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { IconFile, IconShieldCheck, IconSpark, IconUpload, } from "../components/Icons";
import { Button, ErrorNote, Field, PageHeader, Panel, inputClass } from "../components/ui";
import { AGENTS } from "../lib/agents";
import { api, ApiError } from "../lib/api";
const EXAMPLES = [
    {
        label: "Compare two quarters",
        tag: "Database",
        text: "Compare total revenue for the North region in Q2 2025 versus Q3 2025 and report the percentage change.",
    },
    {
        label: "Explain a decline",
        tag: "Database + Research",
        text: "Analyse why North region revenue fell in H2 2025 using the sales database, and check external sources for possible causes.",
    },
    {
        label: "Summarise news",
        tag: "Research",
        text: "Search for news about electronics distribution problems in the northern region in 2025 and summarise what happened, with sources.",
    },
];
const kb = (n) => n < 1024 * 1024 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;
export default function NewTask() {
    const nav = useNavigate();
    const fileInput = useRef(null);
    const [objective, setObjective] = useState("");
    const [selected, setSelected] = useState([]);
    const [deliver, setDeliver] = useState(false);
    const [recipient, setRecipient] = useState("");
    const [maxCost, setMaxCost] = useState("");
    const files = useQuery({ queryKey: ["files"], queryFn: () => api("/files") });
    const upload = useMutation({
        mutationFn: (f) => {
            const fd = new FormData();
            fd.append("file", f);
            return api("/files", { method: "POST", body: fd });
        },
        onSuccess: (f) => {
            files.refetch();
            setSelected((s) => [...new Set([...s, f.id])]);
        },
    });
    const submit = useMutation({
        mutationFn: () => api("/tasks", {
            method: "POST",
            headers: { "Idempotency-Key": crypto.randomUUID() },
            body: JSON.stringify({
                objective,
                file_ids: selected,
                deliver_to: deliver ? { channel: "email", recipient } : null,
                budget: maxCost ? { max_cost_usd: Number(maxCost) } : null,
            }),
        }),
        onSuccess: (r) => nav(`/tasks/${r.task_id}`, { state: { warnings: r.warnings } }),
    });
    const blockedRules = submit.error instanceof ApiError
        ? (submit.error.body?.rules ?? [])
        : [];
    const tooShort = objective.trim().length < 10;
    return (_jsxs(_Fragment, { children: [_jsx(PageHeader, { eyebrow: "Composer", title: "New task", lede: "Describe your business question in plain English. The supervisor builds a validated plan, specialist agents execute via scoped MCP tools, and the critic verifies every figure." }), _jsxs("form", { className: "grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px] items-start", onSubmit: (e) => {
                    e.preventDefault();
                    submit.mutate();
                }, children: [_jsxs("div", { className: "space-y-5", children: [_jsxs(Panel, { className: "p-5 sm:p-6", children: [_jsx(Field, { label: "Business objective", hint: _jsxs("span", { className: "flex items-center justify-between", children: [_jsx("span", { children: "Be specific about time periods, regions, or metrics when known." }), _jsxs("span", { className: "tnum", children: [objective.length, " / 4000"] })] }), children: _jsx("textarea", { className: `${inputClass} min-h-52 text-[15px] leading-relaxed resize-y`, value: objective, onChange: (e) => setObjective(e.target.value), maxLength: 4000, placeholder: "For example: which region's revenue dropped most between Q2 and Q3 2025, and what internal or external factors explain it?" }) }), _jsxs("div", { className: "mt-5 pt-5 border-t border-rule-soft", children: [_jsxs("div", { className: "flex items-center gap-1.5 text-[12px] font-semibold uppercase tracking-[0.05em] text-ink-muted mb-3", children: [_jsx(IconSpark, { className: "size-3.5 text-accent" }), "Starter templates"] }), _jsx("div", { className: "grid sm:grid-cols-3 gap-2.5", children: EXAMPLES.map((x) => (_jsxs("button", { type: "button", onClick: () => setObjective(x.text), className: "text-left p-3 rounded-lg border border-border bg-surface-subtle hover:bg-accent-wash/60 hover:border-accent-border transition-colors cursor-pointer group", children: [_jsx("div", { className: "text-[11px] font-semibold text-accent-hover uppercase tracking-[0.04em]", children: x.tag }), _jsx("div", { className: "text-[13.5px] font-semibold text-ink mt-1 group-hover:text-navy-900", children: x.label }), _jsx("div", { className: "text-[12px] text-ink-muted mt-1 line-clamp-2", children: x.text })] }, x.label))) })] }), _jsxs("div", { className: "mt-6 pt-5 border-t border-rule-soft flex flex-wrap items-center justify-between gap-4", children: [_jsxs("div", { className: "flex items-center gap-2 text-[12.5px] text-ink-muted", children: [_jsx(IconShieldCheck, { className: "size-4 text-accent" }), "Live trace, budget cap, and cancel available during execution."] }), _jsx(Button, { type: "submit", size: "lg", variant: "accent", disabled: submit.isPending || tooShort, children: submit.isPending ? "Starting…" : "Run task" })] })] }), _jsx(ErrorNote, { error: submit.error }), blockedRules.length > 0 && (_jsxs("div", { className: "text-[13px] text-bad-ink bg-bad-wash border border-bad-border rounded-lg px-4 py-3", children: [_jsx("strong", { children: "Blocked by input guardrails:" }), " ", blockedRules.join(", ").replaceAll("_", " "), ". Rephrase the request and try again."] })), _jsxs("div", { className: "px-1 flex flex-wrap items-center gap-x-5 gap-y-2 text-[12px] text-ink-muted", children: [_jsx("span", { className: "font-semibold text-ink-secondary", children: "Available agents:" }), AGENTS.filter((a) => ["database", "data_analyst", "research", "critic"].includes(a.id)).map((a) => (_jsxs("span", { className: "inline-flex items-center gap-1.5", children: [_jsx("span", { className: "size-2 rounded-[2px]", style: { background: a.color } }), a.label] }, a.id)))] })] }), _jsxs("aside", { className: "space-y-4", children: [_jsxs(Panel, { className: "p-5", children: [_jsxs("div", { className: "flex items-center justify-between mb-1", children: [_jsx("h2", { className: "text-[14px] font-[650] text-ink", children: "Attached files" }), selected.length > 0 && (_jsxs("span", { className: "tnum text-[11.5px] font-semibold px-2 py-0.5 rounded-full bg-accent-wash border border-accent-border text-accent-hover", children: [selected.length, " selected"] }))] }), _jsx("p", { className: "text-[12.5px] text-ink-muted mb-3", children: "CSV, XLSX, or PDF files exposed to the Data analyst agent." }), _jsx("input", { ref: fileInput, type: "file", accept: ".csv,.xlsx,.pdf", className: "sr-only", onChange: (e) => {
                                            const f = e.target.files?.[0];
                                            if (f)
                                                upload.mutate(f);
                                            e.target.value = "";
                                        } }), _jsxs("button", { type: "button", onClick: () => fileInput.current?.click(), disabled: upload.isPending, className: "w-full py-3.5 px-4 rounded-lg border border-dashed border-border-strong bg-surface-subtle hover:bg-accent-wash/40 hover:border-accent transition-colors text-center cursor-pointer disabled:opacity-50", children: [_jsx(IconUpload, { className: "size-4 text-ink-secondary mx-auto mb-1" }), _jsx("div", { className: "text-[13px] font-medium text-ink", children: upload.isPending ? "Uploading…" : "Upload CSV, XLSX, or PDF" }), _jsx("div", { className: "text-[11.5px] text-ink-muted mt-0.5", children: "Content-sniffed & owner-scoped" })] }), _jsx("div", { className: "mt-2", children: _jsx(ErrorNote, { error: upload.error }) }), (files.data ?? []).length > 0 && (_jsx("ul", { className: "mt-3 divide-y divide-rule-soft max-h-56 overflow-y-auto thin-scroll", children: (files.data ?? []).map((f) => {
                                            const checked = selected.includes(f.id);
                                            return (_jsx("li", { children: _jsxs("label", { className: `flex items-center gap-2.5 py-2 px-1.5 rounded cursor-pointer transition-colors ${checked ? "bg-accent-wash/60" : "hover:bg-surface-subtle"}`, children: [_jsx("input", { type: "checkbox", className: "accent-[#0d9488] size-4 shrink-0", checked: checked, onChange: (e) => setSelected((s) => e.target.checked ? [...s, f.id] : s.filter((x) => x !== f.id)) }), _jsx(IconFile, { className: "size-3.5 text-ink-muted shrink-0" }), _jsx("span", { className: "truncate flex-1 text-[13px] text-ink font-medium", children: f.filename }), _jsx("span", { className: "text-ink-muted tnum text-[11.5px] shrink-0", children: kb(f.size_bytes) })] }) }, f.id));
                                        }) }))] }), _jsxs(Panel, { className: "p-5 space-y-4", children: [_jsx("h2", { className: "text-[14px] font-[650] text-ink", children: "Governance & limits" }), _jsxs("label", { className: `flex gap-3 p-3 rounded-lg border cursor-pointer transition-colors ${deliver
                                            ? "border-signal-border bg-signal-wash"
                                            : "border-border bg-surface-subtle hover:border-border-strong"}`, children: [_jsx("input", { type: "checkbox", className: "accent-[#d97706] size-4 mt-0.5 shrink-0", checked: deliver, onChange: (e) => setDeliver(e.target.checked) }), _jsxs("span", { className: "text-[13px]", children: [_jsx("span", { className: "font-semibold text-ink block", children: "Email finished report" }), _jsx("span", { className: "block text-[12px] text-ink-secondary mt-0.5", children: "Pauses for human approval before leaving the platform." })] })] }), deliver && (_jsx(Field, { label: "Recipient email", children: _jsx("input", { className: inputClass, type: "email", placeholder: "executive@company.com", required: true, value: recipient, onChange: (e) => setRecipient(e.target.value) }) })), _jsx(Field, { label: "Spending cap (USD)", hint: "Optional override. Server hard budget always applies.", children: _jsxs("div", { className: "relative", children: [_jsx("span", { className: "absolute left-3 top-1/2 -translate-y-1/2 text-[13.5px] text-ink-muted", children: "$" }), _jsx("input", { className: `${inputClass} pl-7 tnum`, type: "number", step: "0.01", min: "0", placeholder: "Default server cap", inputMode: "decimal", value: maxCost, onChange: (e) => setMaxCost(e.target.value) })] }) })] })] })] })] }));
}
