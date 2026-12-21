import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useState } from "react";
import { IconCheck, IconLock, IconShieldCheck } from "../components/Icons";
import { Button, ErrorNote, Field, inputClass } from "../components/ui";
import { AGENTS } from "../lib/agents";
import { login } from "../lib/api";
function BrandMarkDark() {
    return (_jsxs("svg", { viewBox: "0 0 28 28", className: "size-8 shrink-0", "aria-hidden": true, children: [_jsx("rect", { width: "28", height: "28", rx: "7", fill: "#0d9488", fillOpacity: "0.2" }), _jsx("rect", { x: "0.75", y: "0.75", width: "26.5", height: "26.5", rx: "6.25", fill: "none", stroke: "#2dd4bf", strokeOpacity: "0.5", strokeWidth: "1" }), _jsx("path", { d: "M14 6.5l6.5 3.75v7.5L14 21.5l-6.5-3.75v-7.5L14 6.5z", fill: "none", stroke: "#2dd4bf", strokeWidth: "1.5" }), _jsx("path", { d: "M14 6.5v7.5m6.5-3.75L14 14m-6.5-3.75L14 14m0 0v7.5", stroke: "#5eead4", strokeOpacity: "0.65", strokeWidth: "1.2" }), _jsx("circle", { cx: "14", cy: "14", r: "2.2", fill: "#f0fdfa" })] }));
}
/** Crisp architectural preview of the multi-agent swimlane pipeline. */
function PipelinePreview() {
    const rows = [
        { id: "supervisor", start: 2, width: 20, meta: "Plan DAG" },
        { id: "database", start: 24, width: 30, meta: "RO SQL" },
        { id: "data_analyst", start: 24, width: 38, meta: "Stats" },
        { id: "research", start: 28, width: 26, meta: "Web" },
        { id: "critic", start: 64, width: 16, meta: "Verify" },
        { id: "report", start: 81, width: 17, meta: "Assemble" },
    ];
    return (_jsxs("div", { className: "rounded-xl border border-navy-700/80 bg-navy-950/75 p-5 shadow-2xl shadow-black/25", children: [_jsxs("div", { className: "flex items-center justify-between pb-3 mb-3 border-b border-navy-700/70", children: [_jsxs("div", { className: "flex items-center gap-2", children: [_jsx("span", { className: "size-2 rounded-full bg-[#2dd4bf]", "aria-hidden": true }), _jsx("span", { className: "text-[12px] font-medium text-slate-200 tracking-wide", children: "Execution Trace \u00B7 6 Agents" })] }), _jsx("span", { className: "text-[11px] text-slate-400 tnum", children: "Evidence-locked" })] }), _jsx("div", { className: "space-y-2.5", children: rows.map((row) => {
                    const agent = AGENTS.find((a) => a.id === row.id);
                    return (_jsxs("div", { className: "grid grid-cols-[96px_minmax(0,1fr)] items-center gap-3", children: [_jsxs("div", { className: "flex items-center gap-2 text-[12px] text-slate-300 truncate", children: [_jsx("span", { className: "size-2 rounded-[2px] shrink-0", style: { background: agent.id === "research" ? "#94a3b8" : agent.color } }), _jsx("span", { className: "truncate", children: agent.label })] }), _jsx("div", { className: "relative h-6 rounded bg-navy-800/70 border border-navy-700/40 overflow-hidden", children: _jsx("div", { className: "absolute top-1 bottom-1 rounded-[3px] flex items-center px-2", style: {
                                        left: `${row.start}%`,
                                        width: `${row.width}%`,
                                        background: agent.id === "research" ? "#64748b" : agent.color,
                                    }, children: _jsx("span", { className: "text-[10px] font-semibold text-white/95 truncate", children: row.meta }) }) })] }, row.id));
                }) }), _jsxs("div", { className: "mt-4 pt-3 border-t border-navy-700/60 flex items-center justify-between text-[11px] text-slate-400", children: [_jsx("span", { children: "MCP Scope: db.query \u00B7 analytics.calc \u00B7 research.fetch" }), _jsx("span", { className: "text-[#5eead4] font-medium", children: "Checks passed" })] })] }));
}
export default function Login() {
    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [error, setError] = useState(null);
    const [busy, setBusy] = useState(false);
    return (_jsxs("div", { className: "min-h-screen grid lg:grid-cols-[1.15fr_1fr] bg-canvas", children: [_jsxs("div", { className: "hidden lg:flex flex-col justify-between p-12 xl:p-16 bg-navy-900 bg-grid-navy text-slate-100 border-r border-navy-700/60 relative overflow-hidden", children: [_jsxs("div", { className: "flex items-center gap-3 relative z-10", children: [_jsx(BrandMarkDark, {}), _jsxs("div", { className: "leading-none", children: [_jsx("div", { className: "text-[17px] font-[700] tracking-[-0.015em] text-white", children: "AgentHive" }), _jsx("div", { className: "text-[10.5px] tracking-[0.14em] uppercase text-slate-400 mt-0.5", children: "Multi-Agent BI Platform" })] })] }), _jsxs("div", { className: "my-auto py-10 max-w-xl relative z-10", children: [_jsxs("div", { className: "inline-flex items-center gap-2 px-2.5 py-1 rounded-full border border-[#2dd4bf]/30 bg-[#0d9488]/10 text-[#5eead4] text-[12px] font-medium mb-6", children: [_jsx(IconShieldCheck, { className: "size-3.5" }), "Deterministic-first enterprise AI"] }), _jsx("h2", { className: "text-[2rem] xl:text-[2.25rem] leading-[1.16] font-[700] tracking-[-0.025em] text-white", children: "Delegate complex business analysis. Verify every single figure." }), _jsx("p", { className: "mt-4 text-[15px] text-slate-300/90 leading-relaxed max-w-[52ch]", children: "Specialist agents query your database, files, and web sources exclusively through scoped MCP servers. Every number in the final report resolves back to recorded evidence." }), _jsx("div", { className: "mt-8", children: _jsx(PipelinePreview, {}) }), _jsxs("ul", { className: "mt-8 grid grid-cols-3 gap-4 text-[12.5px] text-slate-300", children: [_jsxs("li", { className: "flex items-start gap-2", children: [_jsx(IconCheck, { className: "size-4 text-[#2dd4bf] mt-0.5 shrink-0" }), _jsx("span", { children: "AST-validated read-only SQL" })] }), _jsxs("li", { className: "flex items-start gap-2", children: [_jsx(IconCheck, { className: "size-4 text-[#2dd4bf] mt-0.5 shrink-0" }), _jsx("span", { children: "Full trace & cost audit" })] }), _jsxs("li", { className: "flex items-start gap-2", children: [_jsx(IconCheck, { className: "size-4 text-[#2dd4bf] mt-0.5 shrink-0" }), _jsx("span", { children: "Human-gated delivery" })] })] })] }), _jsxs("div", { className: "flex items-center justify-between text-[12.5px] text-slate-400 relative z-10", children: [_jsx("span", { children: "Self-hosted deployment" }), _jsxs("span", { className: "inline-flex items-center gap-1.5", children: [_jsx(IconLock, { className: "size-3.5" }), "EdDSA JWT \u00B7 httpOnly refresh"] })] })] }), _jsx("div", { className: "grid place-items-center p-6 sm:p-10", children: _jsxs("div", { className: "w-full max-w-[400px]", children: [_jsxs("div", { className: "lg:hidden flex items-center gap-2.5 mb-8", children: [_jsx(BrandMarkDark, {}), _jsx("span", { className: "text-[17px] font-[700] tracking-[-0.015em] text-ink", children: "AgentHive" })] }), _jsxs("div", { className: "bg-surface border border-border rounded-xl p-7 sm:p-8 shadow-[0_1px_2px_rgba(15,23,42,0.04),0_12px_32px_-16px_rgba(15,23,42,0.08)]", children: [_jsxs("div", { className: "mb-6", children: [_jsx("h1", { className: "text-[1.45rem] font-[700] tracking-[-0.02em] text-ink", children: "Sign in" }), _jsx("p", { className: "mt-1 text-[13.5px] text-ink-secondary", children: "Access your workspace and active agent runs." })] }), _jsxs("form", { className: "space-y-4", onSubmit: async (e) => {
                                        e.preventDefault();
                                        setBusy(true);
                                        setError(null);
                                        try {
                                            await login(email, password);
                                        }
                                        catch (err) {
                                            setError(err);
                                        }
                                        finally {
                                            setBusy(false);
                                        }
                                    }, children: [_jsx(Field, { label: "Work email", children: _jsx("input", { className: inputClass, type: "email", autoComplete: "username", placeholder: "analyst@company.com", value: email, onChange: (e) => setEmail(e.target.value), required: true, autoFocus: true }) }), _jsx(Field, { label: "Password", children: _jsx("input", { className: inputClass, type: "password", autoComplete: "current-password", placeholder: "Enter your password", value: password, onChange: (e) => setPassword(e.target.value), required: true }) }), _jsx(ErrorNote, { error: error }), _jsx(Button, { type: "submit", size: "lg", disabled: busy, className: "w-full mt-1", children: busy ? "Signing in…" : "Sign in" })] })] }), _jsxs("p", { className: "mt-5 text-center text-[12.5px] text-ink-muted", children: ["Accounts are provisioned by an administrator via", " ", _jsx("code", { className: "px-1.5 py-0.5 rounded bg-slate-200/70 text-ink-secondary text-[11.5px]", children: "agenthive-admin create-user" })] })] }) })] }));
}
