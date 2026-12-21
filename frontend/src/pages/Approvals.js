import { Fragment as _Fragment, jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { IconCheck, IconChevronRight, IconClock, IconShieldCheck, IconX, } from "../components/Icons";
import { Button, Empty, ErrorNote, MetricStrip, PageHeader, Section, SkeletonTable, Status, Table, fmtTime, inputClass, } from "../components/ui";
import { api } from "../lib/api";
const ACTION_LABEL = {
    deliver_report: "External report delivery (email)",
    send_notification: "Send external notification",
};
const actionLabel = (a) => ACTION_LABEL[a] ?? a.charAt(0).toUpperCase() + a.slice(1).replaceAll("_", " ");
function expiresIn(iso) {
    const mins = Math.round((new Date(iso).getTime() - Date.now()) / 60000);
    if (mins <= 0)
        return "Expiring now";
    if (mins < 60)
        return `Expires in ${mins} min`;
    return `Expires in ${Math.round(mins / 60)} h`;
}
export default function Approvals() {
    const qc = useQueryClient();
    const [reason, setReason] = useState({});
    const [lastDecision, setLastDecision] = useState(null);
    const q = useQuery({
        queryKey: ["approvals"],
        queryFn: () => api("/approvals"),
        refetchInterval: 5000,
    });
    const decide = useMutation({
        mutationFn: ({ id, decision }) => api(`/approvals/${id}`, {
            method: "POST",
            body: JSON.stringify({ decision, reason: reason[id] || null }),
        }),
        onSuccess: (_data, vars) => {
            setLastDecision({ action: vars.action, decision: vars.decision });
            qc.invalidateQueries({ queryKey: ["approvals"] });
        },
    });
    const all = q.data ?? [];
    const pending = all.filter((a) => a.status === "pending");
    const past = all.filter((a) => a.status !== "pending");
    const approvedCount = past.filter((a) => a.status === "approved").length;
    const deniedCount = past.filter((a) => a.status === "denied").length;
    return (_jsxs(_Fragment, { children: [_jsx(PageHeader, { eyebrow: "Human-in-the-loop", title: "Approvals", lede: "Sensitive external actions pause the LangGraph workflow until an authorized reviewer approves or denies them. The notification server independently re-verifies the approval and payload digest." }), _jsxs("div", { className: "space-y-4 mb-6", children: [_jsx(ErrorNote, { error: q.error ?? decide.error }), lastDecision && (_jsxs("div", { className: "flex items-center justify-between gap-3 px-4 py-2.5 rounded-lg bg-good-wash border border-good-border text-[13.5px] text-good-ink", children: [_jsxs("span", { className: "inline-flex items-center gap-2", children: [_jsx(IconCheck, { className: "size-4 text-good" }), "Decision recorded:", " ", _jsx("strong", { children: lastDecision.decision === "approve" ? "Approved" : "Denied" }), " ", "(", actionLabel(lastDecision.action), "). Workflow resume has been queued."] }), _jsx("button", { type: "button", onClick: () => setLastDecision(null), className: "text-good-ink/70 hover:text-good-ink cursor-pointer", "aria-label": "Dismiss confirmation", children: _jsx(IconX, { className: "size-4" }) })] }))] }), q.isLoading ? (_jsx(SkeletonTable, { rows: 4 })) : (_jsxs("div", { className: "space-y-6", children: [_jsx(MetricStrip, { items: [
                            {
                                label: "Pending review",
                                value: pending.length,
                                accent: pending.length > 0 ? "wait" : "default",
                                sub: pending.length > 0 ? "Action required" : "Queue clear",
                            },
                            { label: "Approved", value: approvedCount, accent: approvedCount ? "good" : "default" },
                            { label: "Denied", value: deniedCount, accent: deniedCount ? "bad" : "default" },
                            { label: "Expired", value: past.filter((a) => a.status === "expired").length },
                            { label: "Total decisions", value: all.length },
                        ] }), _jsx(Section, { title: pending.length ? `Waiting for your decision (${pending.length})` : "Pending queue", description: "Review the target action, justification, and linked execution before releasing.", children: pending.length ? (_jsx("ul", { className: "space-y-4", children: pending.map((a) => (_jsxs("li", { className: "relative bg-surface border border-signal-border rounded-lg overflow-hidden shadow-[0_1px_2px_rgba(15,23,42,0.04)]", children: [_jsx("div", { className: "absolute inset-y-0 left-0 w-1.5 bg-signal", "aria-hidden": true }), _jsxs("div", { className: "p-5 pl-6", children: [_jsxs("div", { className: "flex flex-wrap items-start justify-between gap-3", children: [_jsxs("div", { children: [_jsxs("div", { className: "flex flex-wrap items-center gap-2.5", children: [_jsx(Status, { value: "pending" }), _jsx("h3", { className: "font-[650] text-[1.02rem] text-ink", children: actionLabel(a.action) })] }), _jsx("p", { className: "mt-2 text-[14px] text-ink-secondary max-w-[74ch] leading-relaxed", children: a.justification })] }), _jsxs("span", { className: "inline-flex items-center gap-1.5 text-[12px] font-medium px-2.5 py-1 rounded-md bg-signal-wash border border-signal-border text-signal-ink shrink-0", children: [_jsx(IconClock, { className: "size-3.5" }), expiresIn(a.expires_at)] })] }), _jsxs("div", { className: "mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-[12.5px] text-ink-muted", children: [_jsxs("span", { children: ["Requested ", fmtTime(a.created_at)] }), _jsxs("span", { className: "tnum", children: ["ID ", a.id.slice(0, 8)] }), _jsxs(Link, { className: "inline-flex items-center gap-0.5 text-accent-hover font-medium hover:underline underline-offset-2", to: `/tasks/${a.execution_id}`, children: ["Inspect task trace", _jsx(IconChevronRight, { className: "size-3.5" })] })] }), _jsxs("div", { className: "mt-4 pt-4 border-t border-rule-soft flex flex-col sm:flex-row gap-2.5 sm:items-center", children: [_jsx("input", { className: `${inputClass} flex-1 h-9 py-0`, placeholder: "Audit note or reason (optional)", "aria-label": "Reason", value: reason[a.id] ?? "", onChange: (e) => setReason({ ...reason, [a.id]: e.target.value }) }), _jsxs("div", { className: "flex items-center gap-2 shrink-0", children: [_jsxs(Button, { variant: "danger", disabled: decide.isPending, onClick: () => decide.mutate({ id: a.id, decision: "deny", action: a.action }), children: [_jsx(IconX, { className: "size-3.5" }), "Deny"] }), _jsxs(Button, { variant: "accent", disabled: decide.isPending, onClick: () => decide.mutate({ id: a.id, decision: "approve", action: a.action }), children: [_jsx(IconCheck, { className: "size-3.5" }), "Approve & resume"] })] })] })] })] }, a.id))) })) : (_jsx(Empty, { icon: _jsx(IconShieldCheck, { className: "size-5 text-good" }), title: "All caught up", children: "No agents are currently waiting for external-action approval. Requests expire automatically if left undecided." })) }), _jsx(Section, { title: "Decision history", children: _jsx(Table, { head: ["Action", "Outcome", "Task", "Audit note", { label: "Decided", num: true }], rows: past.map((a) => [
                                _jsx("span", { className: "font-medium text-ink", children: actionLabel(a.action) }, "a"),
                                _jsx(Status, { value: a.status }, "s"),
                                _jsx(Link, { to: `/tasks/${a.execution_id}`, className: "text-accent-hover hover:underline underline-offset-2 tnum text-[13px]", children: a.execution_id.slice(0, 8) }, "t"),
                                _jsx("span", { className: "text-ink-secondary", children: a.reason || _jsx("span", { className: "text-ink-muted", children: "\u2013" }) }, "r"),
                                _jsx("span", { className: "text-ink-muted", children: fmtTime(a.decided_at) }, "d"),
                            ]), empty: "No historical decisions recorded yet." }) })] }))] }));
}
