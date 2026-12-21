import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { StrictMode, Suspense, lazy, useEffect, useState } from "react";
import { BrowserRouter, Navigate, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { createRoot } from "react-dom/client";
import "./index.css";
import { IconBarChart, IconDatabase, IconFlask, IconGitBranch, IconLogOut, IconMenu, IconPlus, IconShieldCheck, IconTasks, IconX, } from "./components/Icons";
import { Loading } from "./components/ui";
import { api, logout, onAuthChange, refresh } from "./lib/api";
import Approvals from "./pages/Approvals";
import Login from "./pages/Login";
import Memory from "./pages/Memory";
import NewTask from "./pages/NewTask";
import TaskDetail from "./pages/TaskDetail";
import Tasks from "./pages/Tasks";
// Chart-heavy admin pages are code-split (recharts is the bulk of the bundle).
const Dashboard = lazy(() => import("./pages/Dashboard"));
const Evaluations = lazy(() => import("./pages/Evaluations"));
const RoutingPage = lazy(() => import("./pages/Routing"));
const qc = new QueryClient({
    defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } },
});
/** Crisp geometric emblem: hexagonal node cluster representing multi-agent orchestration. */
export function BrandMark({ className = "size-7" }) {
    return (_jsxs("svg", { viewBox: "0 0 28 28", className: className, "aria-hidden": true, children: [_jsx("rect", { width: "28", height: "28", rx: "7", fill: "#0d9488", fillOpacity: "0.16" }), _jsx("rect", { x: "0.75", y: "0.75", width: "26.5", height: "26.5", rx: "6.25", fill: "none", stroke: "#2dd4bf", strokeOpacity: "0.45", strokeWidth: "1" }), _jsx("path", { d: "M14 6.5l6.5 3.75v7.5L14 21.5l-6.5-3.75v-7.5L14 6.5z", fill: "none", stroke: "#2dd4bf", strokeWidth: "1.5" }), _jsx("path", { d: "M14 6.5v7.5m6.5-3.75L14 14m-6.5-3.75L14 14m0 0v7.5", stroke: "#5eead4", strokeOpacity: "0.65", strokeWidth: "1.2" }), _jsx("circle", { cx: "14", cy: "14", r: "2.2", fill: "#f0fdfa" })] }));
}
const ROUTE_META = [
    { match: /^\/tasks\/new/, label: "New task", group: "Workspace" },
    { match: /^\/tasks\/.+/, label: "Execution trace", group: "Workspace" },
    { match: /^\/tasks/, label: "Tasks", group: "Workspace" },
    { match: /^\/approvals/, label: "Approvals", group: "Workspace" },
    { match: /^\/memory/, label: "Memory", group: "Workspace" },
    { match: /^\/dashboard/, label: "Analytics", group: "Administration" },
    { match: /^\/evaluations/, label: "Evaluations", group: "Administration" },
    { match: /^\/routing/, label: "Routing", group: "Administration" },
];
function initials(email) {
    if (!email)
        return "AH";
    const local = email.split("@")[0] ?? email;
    const parts = local.split(/[._-]+/).filter(Boolean);
    if (parts.length >= 2)
        return (parts[0][0] + parts[1][0]).toUpperCase();
    return local.slice(0, 2).toUpperCase();
}
function SidebarContent({ me, waiting, onNavigate, }) {
    const admin = me?.role === "admin";
    const navItem = ({ isActive }) => `group relative flex items-center gap-2.5 h-9 px-3 rounded-md text-[13.5px] font-medium transition-colors duration-150 ${isActive
        ? "bg-navy-800 text-white before:absolute before:left-0 before:top-1.5 before:bottom-1.5 before:w-[3px] before:rounded-r before:bg-[#2dd4bf]"
        : "text-slate-300/85 hover:bg-navy-800/60 hover:text-white"}`;
    return (_jsxs("div", { className: "flex flex-col h-full bg-navy-900 text-slate-200 select-none", children: [_jsxs("div", { className: "h-14 px-4 flex items-center justify-between border-b border-navy-700/80 shrink-0", children: [_jsxs(NavLink, { to: "/tasks", onClick: onNavigate, className: "flex items-center gap-2.5 focus-visible:outline-[#2dd4bf]", "aria-label": "AgentHive home", children: [_jsx(BrandMark, { className: "size-7 shrink-0" }), _jsxs("div", { className: "leading-none", children: [_jsx("div", { className: "text-[15px] font-[700] tracking-[-0.015em] text-white", children: "AgentHive" }), _jsx("div", { className: "text-[10px] font-medium tracking-[0.12em] uppercase text-slate-400 mt-0.5", children: "Intelligence" })] })] }), onNavigate && (_jsx("button", { type: "button", onClick: onNavigate, "aria-label": "Close navigation", className: "lg:hidden size-8 grid place-items-center rounded-md text-slate-400 hover:text-white hover:bg-navy-800", children: _jsx(IconX, { className: "size-4" }) }))] }), _jsx("div", { className: "px-3 pt-4 pb-2", children: _jsxs(NavLink, { to: "/tasks/new", onClick: onNavigate, className: "flex items-center justify-center gap-2 h-9 px-3 rounded-md bg-accent text-white text-[13.5px] font-medium hover:bg-accent-hover transition-colors", children: [_jsx(IconPlus, { className: "size-4" }), "New task"] }) }), _jsxs("div", { className: "flex-1 overflow-y-auto px-3 py-3 space-y-6 thin-scroll", children: [_jsxs("nav", { "aria-label": "Main", className: "space-y-0.5", children: [_jsx("div", { className: "px-3 pb-1.5 text-[10.5px] font-semibold uppercase tracking-[0.09em] text-slate-400/80", children: "Workspace" }), _jsxs(NavLink, { to: "/tasks", end: true, onClick: onNavigate, className: navItem, children: [_jsx(IconTasks, { className: "size-4 opacity-85" }), _jsx("span", { children: "Tasks" })] }), _jsxs(NavLink, { to: "/approvals", onClick: onNavigate, className: navItem, children: [_jsx(IconShieldCheck, { className: "size-4 opacity-85" }), _jsx("span", { className: "flex-1", children: "Approvals" }), waiting > 0 && (_jsx("span", { className: "tnum min-w-5 h-5 px-1.5 rounded-full bg-signal text-white text-[11px] font-semibold inline-grid place-items-center", "aria-label": `${waiting} waiting`, children: waiting }))] }), _jsxs(NavLink, { to: "/memory", onClick: onNavigate, className: navItem, children: [_jsx(IconDatabase, { className: "size-4 opacity-85" }), _jsx("span", { children: "Memory" })] })] }), admin && (_jsxs("nav", { "aria-label": "Administration", className: "space-y-0.5", children: [_jsx("div", { className: "px-3 pb-1.5 text-[10.5px] font-semibold uppercase tracking-[0.09em] text-slate-400/80", children: "Platform" }), _jsxs(NavLink, { to: "/dashboard", onClick: onNavigate, className: navItem, children: [_jsx(IconBarChart, { className: "size-4 opacity-85" }), _jsx("span", { children: "Analytics" })] }), _jsxs(NavLink, { to: "/evaluations", onClick: onNavigate, className: navItem, children: [_jsx(IconFlask, { className: "size-4 opacity-85" }), _jsx("span", { children: "Evaluations" })] }), _jsxs(NavLink, { to: "/routing", onClick: onNavigate, className: navItem, children: [_jsx(IconGitBranch, { className: "size-4 opacity-85" }), _jsx("span", { children: "Routing" })] })] }))] }), _jsx("div", { className: "p-3 border-t border-navy-700/80 shrink-0", children: _jsxs("div", { className: "flex items-center gap-2.5 px-2 py-2 rounded-md bg-navy-800/55 border border-navy-700/60", children: [_jsx("div", { "aria-hidden": true, className: "size-8 rounded-md bg-[#0d9488]/20 border border-[#2dd4bf]/30 text-[#5eead4] text-[12px] font-semibold grid place-items-center shrink-0", children: initials(me?.email) }), _jsxs("div", { className: "min-w-0 flex-1 leading-tight", children: [_jsx("div", { className: "text-[12.5px] font-medium text-white truncate", title: me?.email, children: me?.email ?? "Signed in" }), _jsx("div", { className: "text-[11px] text-slate-400 capitalize mt-0.5", children: me?.role ?? "member" })] }), _jsx("button", { type: "button", onClick: () => logout(), title: "Sign out", "aria-label": "Sign out", className: "size-7 grid place-items-center rounded text-slate-400 hover:text-white hover:bg-navy-700/70 transition-colors cursor-pointer", children: _jsx(IconLogOut, { className: "size-3.5" }) })] }) })] }));
}
function Shell() {
    const location = useLocation();
    const [drawerOpen, setDrawerOpen] = useState(false);
    const me = useQuery({ queryKey: ["me"], queryFn: () => api("/auth/me") });
    const approvals = useQuery({
        queryKey: ["approvals"],
        queryFn: () => api("/approvals"),
        refetchInterval: 10000,
    });
    const waiting = (approvals.data ?? []).filter((a) => a.status === "pending").length;
    const meta = ROUTE_META.find((r) => r.match.test(location.pathname)) ?? {
        label: "Tasks",
        group: "Workspace",
    };
    useEffect(() => {
        setDrawerOpen(false);
    }, [location.pathname]);
    return (_jsxs("div", { className: "min-h-screen flex bg-canvas", children: [_jsx("a", { href: "#main", className: "sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:px-3 focus:py-2 focus:rounded-md focus:bg-navy-900 focus:text-white focus:text-sm", children: "Skip to content" }), _jsx("aside", { className: "hidden lg:block w-[236px] shrink-0 sticky top-0 h-screen border-r border-navy-700/50", children: _jsx(SidebarContent, { me: me.data, waiting: waiting }) }), drawerOpen && (_jsxs("div", { className: "lg:hidden fixed inset-0 z-40 flex", children: [_jsx("button", { type: "button", "aria-label": "Close menu backdrop", className: "fixed inset-0 bg-navy-950/60 backdrop-blur-[1px]", onClick: () => setDrawerOpen(false) }), _jsx("aside", { className: "relative w-[256px] max-w-[82vw] h-full shadow-2xl", children: _jsx(SidebarContent, { me: me.data, waiting: waiting, onNavigate: () => setDrawerOpen(false) }) })] })), _jsxs("div", { className: "flex-1 min-w-0 flex flex-col", children: [_jsxs("header", { className: "sticky top-0 z-20 h-14 bg-surface/95 backdrop-blur border-b border-border px-4 sm:px-6 lg:px-8 flex items-center justify-between gap-4", children: [_jsxs("div", { className: "flex items-center gap-3 min-w-0", children: [_jsx("button", { type: "button", onClick: () => setDrawerOpen(true), "aria-label": "Open navigation", className: "lg:hidden size-8 -ml-1 grid place-items-center rounded-md border border-border text-ink-secondary hover:text-ink hover:bg-surface-subtle", children: _jsx(IconMenu, { className: "size-4" }) }), _jsxs("div", { className: "flex items-center gap-2 text-[13px] min-w-0", children: [_jsx("span", { className: "text-ink-muted hidden sm:inline", children: meta.group }), _jsx("span", { className: "text-slate-300 hidden sm:inline", "aria-hidden": true, children: "/" }), _jsx("span", { className: "font-semibold text-ink truncate", children: meta.label })] })] }), _jsxs("div", { className: "flex items-center gap-3 shrink-0", children: [waiting > 0 && (_jsxs(NavLink, { to: "/approvals", className: "inline-flex items-center gap-1.5 h-7 px-2.5 rounded-full bg-signal-wash border border-signal-border text-signal-ink text-[12px] font-medium hover:bg-amber-100/80 transition-colors", children: [_jsx("span", { className: "size-1.5 rotate-45 bg-signal", "aria-hidden": true }), _jsxs("span", { className: "tnum", children: [waiting, " pending approval", waiting === 1 ? "" : "s"] })] })), _jsxs("span", { className: "hidden md:inline-flex items-center gap-1.5 text-[12px] text-ink-muted", children: [_jsx("span", { className: "size-1.5 rounded-full bg-good", "aria-hidden": true }), "Read-only MCP enforced"] })] })] }), _jsx("main", { id: "main", className: "flex-1 w-full max-w-[1320px] mx-auto px-4 sm:px-6 lg:px-8 py-7 pb-16", children: _jsx(Suspense, { fallback: _jsx(Loading, {}), children: _jsxs(Routes, { children: [_jsx(Route, { path: "/tasks", element: _jsx(Tasks, {}) }), _jsx(Route, { path: "/tasks/new", element: _jsx(NewTask, {}) }), _jsx(Route, { path: "/tasks/:id", element: _jsx(TaskDetail, {}) }), _jsx(Route, { path: "/approvals", element: _jsx(Approvals, {}) }), _jsx(Route, { path: "/memory", element: _jsx(Memory, {}) }), _jsx(Route, { path: "/dashboard", element: _jsx(Dashboard, {}) }), _jsx(Route, { path: "/evaluations", element: _jsx(Evaluations, {}) }), _jsx(Route, { path: "/routing", element: _jsx(RoutingPage, {}) }), _jsx(Route, { path: "*", element: _jsx(Navigate, { to: "/tasks", replace: true }) })] }) }) })] })] }));
}
function App() {
    const [authed, setAuthed] = useState(null);
    useEffect(() => {
        const off = onAuthChange((a) => {
            setAuthed(a);
            if (!a)
                qc.clear();
        });
        refresh().then(setAuthed);
        return () => {
            off();
        };
    }, []);
    if (authed === null) {
        return (_jsx("div", { className: "min-h-screen grid place-items-center bg-canvas", children: _jsxs("div", { className: "flex flex-col items-center gap-3", children: [_jsx(BrandMark, { className: "size-9" }), _jsx("p", { className: "text-[13.5px] text-ink-secondary", role: "status", children: "Restoring your session\u2026" })] }) }));
    }
    return authed ? _jsx(Shell, {}) : _jsx(Login, {});
}
createRoot(document.getElementById("root")).render(_jsx(StrictMode, { children: _jsx(QueryClientProvider, { client: qc, children: _jsx(BrowserRouter, { children: _jsx(App, {}) }) }) }));
