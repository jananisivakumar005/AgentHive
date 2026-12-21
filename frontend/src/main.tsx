import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { StrictMode, Suspense, lazy, useEffect, useState } from "react";
import { BrowserRouter, Navigate, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { createRoot } from "react-dom/client";
import "./index.css";
import {
  IconBarChart,
  IconDatabase,
  IconFlask,
  IconGitBranch,
  IconLogOut,
  IconMenu,
  IconPlus,
  IconShieldCheck,
  IconTasks,
  IconX,
} from "./components/Icons";
import { Loading } from "./components/ui";
import { api, logout, onAuthChange, refresh } from "./lib/api";
import type { Approval, Me } from "./lib/types";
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
export function BrandMark({ className = "size-7" }: { className?: string }) {
  return (
    <svg viewBox="0 0 28 28" className={className} aria-hidden>
      <rect width="28" height="28" rx="7" fill="#0d9488" fillOpacity="0.16" />
      <rect
        x="0.75"
        y="0.75"
        width="26.5"
        height="26.5"
        rx="6.25"
        fill="none"
        stroke="#2dd4bf"
        strokeOpacity="0.45"
        strokeWidth="1"
      />
      <path
        d="M14 6.5l6.5 3.75v7.5L14 21.5l-6.5-3.75v-7.5L14 6.5z"
        fill="none"
        stroke="#2dd4bf"
        strokeWidth="1.5"
      />
      <path d="M14 6.5v7.5m6.5-3.75L14 14m-6.5-3.75L14 14m0 0v7.5" stroke="#5eead4" strokeOpacity="0.65" strokeWidth="1.2" />
      <circle cx="14" cy="14" r="2.2" fill="#f0fdfa" />
    </svg>
  );
}

const ROUTE_META: { match: RegExp; label: string; group: string }[] = [
  { match: /^\/tasks\/new/, label: "New task", group: "Workspace" },
  { match: /^\/tasks\/.+/, label: "Execution trace", group: "Workspace" },
  { match: /^\/tasks/, label: "Tasks", group: "Workspace" },
  { match: /^\/approvals/, label: "Approvals", group: "Workspace" },
  { match: /^\/memory/, label: "Memory", group: "Workspace" },
  { match: /^\/dashboard/, label: "Analytics", group: "Administration" },
  { match: /^\/evaluations/, label: "Evaluations", group: "Administration" },
  { match: /^\/routing/, label: "Routing", group: "Administration" },
];

function initials(email: string | undefined): string {
  if (!email) return "AH";
  const local = email.split("@")[0] ?? email;
  const parts = local.split(/[._-]+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return local.slice(0, 2).toUpperCase();
}

function SidebarContent({
  me,
  waiting,
  onNavigate,
}: {
  me: Me | undefined;
  waiting: number;
  onNavigate?: () => void;
}) {
  const admin = me?.role === "admin";
  const navItem = ({ isActive }: { isActive: boolean }) =>
    `group relative flex items-center gap-2.5 h-9 px-3 rounded-md text-[13.5px] font-medium transition-colors duration-150 ${
      isActive
        ? "bg-navy-800 text-white before:absolute before:left-0 before:top-1.5 before:bottom-1.5 before:w-[3px] before:rounded-r before:bg-[#2dd4bf]"
        : "text-slate-300/85 hover:bg-navy-800/60 hover:text-white"
    }`;

  return (
    <div className="flex flex-col h-full bg-navy-900 text-slate-200 select-none">
      {/* Brand header */}
      <div className="h-14 px-4 flex items-center justify-between border-b border-navy-700/80 shrink-0">
        <NavLink
          to="/tasks"
          onClick={onNavigate}
          className="flex items-center gap-2.5 focus-visible:outline-[#2dd4bf]"
          aria-label="AgentHive home"
        >
          <BrandMark className="size-7 shrink-0" />
          <div className="leading-none">
            <div className="text-[15px] font-[700] tracking-[-0.015em] text-white">AgentHive</div>
            <div className="text-[10px] font-medium tracking-[0.12em] uppercase text-slate-400 mt-0.5">
              Intelligence
            </div>
          </div>
        </NavLink>
        {onNavigate && (
          <button
            type="button"
            onClick={onNavigate}
            aria-label="Close navigation"
            className="lg:hidden size-8 grid place-items-center rounded-md text-slate-400 hover:text-white hover:bg-navy-800"
          >
            <IconX className="size-4" />
          </button>
        )}
      </div>

      {/* Primary CTA */}
      <div className="px-3 pt-4 pb-2">
        <NavLink
          to="/tasks/new"
          onClick={onNavigate}
          className="flex items-center justify-center gap-2 h-9 px-3 rounded-md bg-accent text-white text-[13.5px] font-medium hover:bg-accent-hover transition-colors"
        >
          <IconPlus className="size-4" />
          New task
        </NavLink>
      </div>

      {/* Nav links */}
      <div className="flex-1 overflow-y-auto px-3 py-3 space-y-6 thin-scroll">
        <nav aria-label="Main" className="space-y-0.5">
          <div className="px-3 pb-1.5 text-[10.5px] font-semibold uppercase tracking-[0.09em] text-slate-400/80">
            Workspace
          </div>
          <NavLink to="/tasks" end onClick={onNavigate} className={navItem}>
            <IconTasks className="size-4 opacity-85" />
            <span>Tasks</span>
          </NavLink>
          <NavLink to="/approvals" onClick={onNavigate} className={navItem}>
            <IconShieldCheck className="size-4 opacity-85" />
            <span className="flex-1">Approvals</span>
            {waiting > 0 && (
              <span
                className="tnum min-w-5 h-5 px-1.5 rounded-full bg-signal text-white text-[11px] font-semibold inline-grid place-items-center"
                aria-label={`${waiting} waiting`}
              >
                {waiting}
              </span>
            )}
          </NavLink>
          <NavLink to="/memory" onClick={onNavigate} className={navItem}>
            <IconDatabase className="size-4 opacity-85" />
            <span>Memory</span>
          </NavLink>
        </nav>

        {admin && (
          <nav aria-label="Administration" className="space-y-0.5">
            <div className="px-3 pb-1.5 text-[10.5px] font-semibold uppercase tracking-[0.09em] text-slate-400/80">
              Platform
            </div>
            <NavLink to="/dashboard" onClick={onNavigate} className={navItem}>
              <IconBarChart className="size-4 opacity-85" />
              <span>Analytics</span>
            </NavLink>
            <NavLink to="/evaluations" onClick={onNavigate} className={navItem}>
              <IconFlask className="size-4 opacity-85" />
              <span>Evaluations</span>
            </NavLink>
            <NavLink to="/routing" onClick={onNavigate} className={navItem}>
              <IconGitBranch className="size-4 opacity-85" />
              <span>Routing</span>
            </NavLink>
          </nav>
        )}
      </div>

      {/* User profile footer */}
      <div className="p-3 border-t border-navy-700/80 shrink-0">
        <div className="flex items-center gap-2.5 px-2 py-2 rounded-md bg-navy-800/55 border border-navy-700/60">
          <div
            aria-hidden
            className="size-8 rounded-md bg-[#0d9488]/20 border border-[#2dd4bf]/30 text-[#5eead4] text-[12px] font-semibold grid place-items-center shrink-0"
          >
            {initials(me?.email)}
          </div>
          <div className="min-w-0 flex-1 leading-tight">
            <div className="text-[12.5px] font-medium text-white truncate" title={me?.email}>
              {me?.email ?? "Signed in"}
            </div>
            <div className="text-[11px] text-slate-400 capitalize mt-0.5">
              {me?.role ?? "member"}
            </div>
          </div>
          <button
            type="button"
            onClick={() => logout()}
            title="Sign out"
            aria-label="Sign out"
            className="size-7 grid place-items-center rounded text-slate-400 hover:text-white hover:bg-navy-700/70 transition-colors cursor-pointer"
          >
            <IconLogOut className="size-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}

function Shell() {
  const location = useLocation();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<Me>("/auth/me") });
  const approvals = useQuery({
    queryKey: ["approvals"],
    queryFn: () => api<Approval[]>("/approvals"),
    refetchInterval: 10000,
  });
  const waiting = (approvals.data ?? []).filter((a) => a.status === "pending").length;
  const meta =
    ROUTE_META.find((r) => r.match.test(location.pathname)) ?? {
      label: "Tasks",
      group: "Workspace",
    };

  useEffect(() => {
    setDrawerOpen(false);
  }, [location.pathname]);

  return (
    <div className="min-h-screen flex bg-canvas">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:px-3 focus:py-2 focus:rounded-md focus:bg-navy-900 focus:text-white focus:text-sm"
      >
        Skip to content
      </a>

      {/* Desktop fixed midnight sidebar */}
      <aside className="hidden lg:block w-[236px] shrink-0 sticky top-0 h-screen border-r border-navy-700/50">
        <SidebarContent me={me.data} waiting={waiting} />
      </aside>

      {/* Mobile slide-over drawer */}
      {drawerOpen && (
        <div className="lg:hidden fixed inset-0 z-40 flex">
          <button
            type="button"
            aria-label="Close menu backdrop"
            className="fixed inset-0 bg-navy-950/60 backdrop-blur-[1px]"
            onClick={() => setDrawerOpen(false)}
          />
          <aside className="relative w-[256px] max-w-[82vw] h-full shadow-2xl">
            <SidebarContent
              me={me.data}
              waiting={waiting}
              onNavigate={() => setDrawerOpen(false)}
            />
          </aside>
        </div>
      )}

      {/* Main workspace column */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="sticky top-0 z-20 h-14 bg-surface/95 backdrop-blur border-b border-border px-4 sm:px-6 lg:px-8 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open navigation"
              className="lg:hidden size-8 -ml-1 grid place-items-center rounded-md border border-border text-ink-secondary hover:text-ink hover:bg-surface-subtle"
            >
              <IconMenu className="size-4" />
            </button>
            <div className="flex items-center gap-2 text-[13px] min-w-0">
              <span className="text-ink-muted hidden sm:inline">{meta.group}</span>
              <span className="text-slate-300 hidden sm:inline" aria-hidden>
                /
              </span>
              <span className="font-semibold text-ink truncate">{meta.label}</span>
            </div>
          </div>

          <div className="flex items-center gap-3 shrink-0">
            {waiting > 0 && (
              <NavLink
                to="/approvals"
                className="inline-flex items-center gap-1.5 h-7 px-2.5 rounded-full bg-signal-wash border border-signal-border text-signal-ink text-[12px] font-medium hover:bg-amber-100/80 transition-colors"
              >
                <span className="size-1.5 rotate-45 bg-signal" aria-hidden />
                <span className="tnum">
                  {waiting} pending approval{waiting === 1 ? "" : "s"}
                </span>
              </NavLink>
            )}
            <span className="hidden md:inline-flex items-center gap-1.5 text-[12px] text-ink-muted">
              <span className="size-1.5 rounded-full bg-good" aria-hidden />
              Read-only MCP enforced
            </span>
          </div>
        </header>

        <main id="main" className="flex-1 w-full max-w-[1320px] mx-auto px-4 sm:px-6 lg:px-8 py-7 pb-16">
          <Suspense fallback={<Loading />}>
            <Routes>
              <Route path="/tasks" element={<Tasks />} />
              <Route path="/tasks/new" element={<NewTask />} />
              <Route path="/tasks/:id" element={<TaskDetail />} />
              <Route path="/approvals" element={<Approvals />} />
              <Route path="/memory" element={<Memory />} />
              <Route path="/dashboard" element={<Dashboard />} />
              <Route path="/evaluations" element={<Evaluations />} />
              <Route path="/routing" element={<RoutingPage />} />
              <Route path="*" element={<Navigate to="/tasks" replace />} />
            </Routes>
          </Suspense>
        </main>
      </div>
    </div>
  );
}

function App() {
  const [authed, setAuthed] = useState<boolean | null>(null);
  useEffect(() => {
    const off = onAuthChange((a) => {
      setAuthed(a);
      if (!a) qc.clear();
    });
    refresh().then(setAuthed);
    return () => {
      off();
    };
  }, []);
  if (authed === null) {
    return (
      <div className="min-h-screen grid place-items-center bg-canvas">
        <div className="flex flex-col items-center gap-3">
          <BrandMark className="size-9" />
          <p className="text-[13.5px] text-ink-secondary" role="status">
            Restoring your session…
          </p>
        </div>
      </div>
    );
  }
  return authed ? <Shell /> : <Login />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
