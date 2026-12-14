import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { StrictMode, Suspense, lazy, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, NavLink, Route, Routes } from "react-router-dom";
import "./index.css";
import { api, logout, onAuthChange, refresh } from "./lib/api";
import { AGENTS } from "./lib/agents";
import type { Approval, Me } from "./lib/types";
import { Loading } from "./components/ui";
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

const qc = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } });

function Mark() {
  // Six agents around a shared task: the product in one glyph.
  const pts = AGENTS.map((a, i) => {
    const t = (Math.PI / 3) * i - Math.PI / 2;
    return { c: a.color, x: 12 + 8 * Math.cos(t), y: 12 + 8 * Math.sin(t) };
  });
  return (
    <svg viewBox="0 0 24 24" className="size-6" aria-hidden>
      <circle cx="12" cy="12" r="3" fill="currentColor" />
      {pts.map((p) => <circle key={p.c} cx={p.x} cy={p.y} r="2.4" fill={p.c} />)}
    </svg>
  );
}

function Shell() {
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<Me>("/auth/me") });
  const approvals = useQuery({ queryKey: ["approvals"], queryFn: () => api<Approval[]>("/approvals"), refetchInterval: 10000 });
  const waiting = (approvals.data ?? []).filter((a) => a.status === "pending").length;
  const admin = me.data?.role === "admin";
  const link = ({ isActive }: { isActive: boolean }) =>
    `relative h-14 inline-flex items-center gap-2 text-[15px] whitespace-nowrap ${isActive
      ? "text-ink font-semibold after:absolute after:inset-x-0 after:bottom-0 after:h-[3px] after:bg-ink"
      : "text-graphite hover:text-ink"}`;
  return (
    <div className="min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:m-2 focus:p-2 focus:bg-sheet">Skip to content</a>
      <header className="border-b border-rule bg-paper/95 backdrop-blur sticky top-0 z-20">
        <div className="max-w-[1240px] mx-auto px-5 flex items-center gap-7 overflow-x-auto">
          <NavLink to="/tasks" className="flex items-center gap-2 font-[700] text-[17px] tracking-[-0.01em] shrink-0" aria-label="AgentHive home">
            <Mark />AgentHive
          </NavLink>
          <nav aria-label="Main" className="flex items-center gap-6">
            <NavLink to="/tasks" className={link} end>Tasks</NavLink>
            <NavLink to="/tasks/new" className={link}>New task</NavLink>
            <NavLink to="/approvals" className={link}>
              Approvals
              {waiting > 0 && <span className="tnum min-w-5 h-5 px-1.5 rounded-full bg-signal text-white text-xs font-semibold inline-grid place-items-center"
                aria-label={`${waiting} waiting`}>{waiting}</span>}
            </NavLink>
            <NavLink to="/memory" className={link}>Memory</NavLink>
          </nav>
          {admin && (
            <nav aria-label="Administration" className="flex items-center gap-6 pl-6 border-l border-rule">
              <NavLink to="/dashboard" className={link}>Overview</NavLink>
              <NavLink to="/evaluations" className={link}>Evaluations</NavLink>
              <NavLink to="/routing" className={link}>Routing</NavLink>
            </nav>
          )}
          <div className="ml-auto flex items-center gap-4 text-sm shrink-0">
            <span className="text-graphite hidden md:inline" title={me.data?.role}>{me.data?.email}</span>
            <button className="text-ink underline-offset-4 hover:underline" onClick={() => logout()}>Sign out</button>
          </div>
        </div>
      </header>
      <main id="main" className="max-w-[1240px] mx-auto px-5 pt-8 pb-16">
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
  );
}

function App() {
  const [authed, setAuthed] = useState<boolean | null>(null);
  useEffect(() => {
    const off = onAuthChange((a) => {
      setAuthed(a);
      if (!a) qc.clear();
    });
    refresh().then(setAuthed); // restore the session from the refresh cookie
    return () => { off(); };
  }, []);
  if (authed === null) return <Loading what="Restoring your session" />;
  return authed ? <Shell /> : <Login />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <BrowserRouter><App /></BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
