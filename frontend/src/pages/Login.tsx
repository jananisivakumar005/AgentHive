import { useState } from "react";
import { IconCheck, IconLock, IconShieldCheck } from "../components/Icons";
import { Button, ErrorNote, Field, inputClass } from "../components/ui";
import { AGENTS } from "../lib/agents";
import { login } from "../lib/api";

function BrandMarkDark() {
  return (
    <svg viewBox="0 0 28 28" className="size-8 shrink-0" aria-hidden>
      <rect width="28" height="28" rx="7" fill="#0d9488" fillOpacity="0.2" />
      <rect
        x="0.75"
        y="0.75"
        width="26.5"
        height="26.5"
        rx="6.25"
        fill="none"
        stroke="#2dd4bf"
        strokeOpacity="0.5"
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

/** Crisp architectural preview of the multi-agent swimlane pipeline. */
function PipelinePreview() {
  const rows: { id: string; start: number; width: number; meta: string }[] = [
    { id: "supervisor", start: 2, width: 20, meta: "Plan DAG" },
    { id: "database", start: 24, width: 30, meta: "RO SQL" },
    { id: "data_analyst", start: 24, width: 38, meta: "Stats" },
    { id: "research", start: 28, width: 26, meta: "Web" },
    { id: "critic", start: 64, width: 16, meta: "Verify" },
    { id: "report", start: 81, width: 17, meta: "Assemble" },
  ];
  return (
    <div className="rounded-xl border border-navy-700/80 bg-navy-950/75 p-5 shadow-2xl shadow-black/25">
      <div className="flex items-center justify-between pb-3 mb-3 border-b border-navy-700/70">
        <div className="flex items-center gap-2">
          <span className="size-2 rounded-full bg-[#2dd4bf]" aria-hidden />
          <span className="text-[12px] font-medium text-slate-200 tracking-wide">
            Execution Trace · 6 Agents
          </span>
        </div>
        <span className="text-[11px] text-slate-400 tnum">Evidence-locked</span>
      </div>
      <div className="space-y-2.5">
        {rows.map((row) => {
          const agent = AGENTS.find((a) => a.id === row.id)!;
          return (
            <div key={row.id} className="grid grid-cols-[96px_minmax(0,1fr)] items-center gap-3">
              <div className="flex items-center gap-2 text-[12px] text-slate-300 truncate">
                <span
                  className="size-2 rounded-[2px] shrink-0"
                  style={{ background: agent.id === "research" ? "#94a3b8" : agent.color }}
                />
                <span className="truncate">{agent.label}</span>
              </div>
              <div className="relative h-6 rounded bg-navy-800/70 border border-navy-700/40 overflow-hidden">
                <div
                  className="absolute top-1 bottom-1 rounded-[3px] flex items-center px-2"
                  style={{
                    left: `${row.start}%`,
                    width: `${row.width}%`,
                    background: agent.id === "research" ? "#64748b" : agent.color,
                  }}
                >
                  <span className="text-[10px] font-semibold text-white/95 truncate">
                    {row.meta}
                  </span>
                </div>
              </div>
            </div>
          );
        })}
      </div>
      <div className="mt-4 pt-3 border-t border-navy-700/60 flex items-center justify-between text-[11px] text-slate-400">
        <span>MCP Scope: db.query · analytics.calc · research.fetch</span>
        <span className="text-[#5eead4] font-medium">Checks passed</span>
      </div>
    </div>
  );
}

export default function Login() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  return (
    <div className="min-h-screen grid lg:grid-cols-[1.15fr_1fr] bg-canvas">
      {/* Left architectural showcase */}
      <div className="hidden lg:flex flex-col justify-between p-12 xl:p-16 bg-navy-900 bg-grid-navy text-slate-100 border-r border-navy-700/60 relative overflow-hidden">
        <div className="flex items-center gap-3 relative z-10">
          <BrandMarkDark />
          <div className="leading-none">
            <div className="text-[17px] font-[700] tracking-[-0.015em] text-white">AgentHive</div>
            <div className="text-[10.5px] tracking-[0.14em] uppercase text-slate-400 mt-0.5">
              Multi-Agent BI Platform
            </div>
          </div>
        </div>

        <div className="my-auto py-10 max-w-xl relative z-10">
          <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full border border-[#2dd4bf]/30 bg-[#0d9488]/10 text-[#5eead4] text-[12px] font-medium mb-6">
            <IconShieldCheck className="size-3.5" />
            Deterministic-first enterprise AI
          </div>
          <h2 className="text-[2rem] xl:text-[2.25rem] leading-[1.16] font-[700] tracking-[-0.025em] text-white">
            Delegate complex business analysis. Verify every single figure.
          </h2>
          <p className="mt-4 text-[15px] text-slate-300/90 leading-relaxed max-w-[52ch]">
            Specialist agents query your database, files, and web sources exclusively through scoped MCP servers. Every number in the final report resolves back to recorded evidence.
          </p>

          <div className="mt-8">
            <PipelinePreview />
          </div>

          <ul className="mt-8 grid grid-cols-3 gap-4 text-[12.5px] text-slate-300">
            <li className="flex items-start gap-2">
              <IconCheck className="size-4 text-[#2dd4bf] mt-0.5 shrink-0" />
              <span>AST-validated read-only SQL</span>
            </li>
            <li className="flex items-start gap-2">
              <IconCheck className="size-4 text-[#2dd4bf] mt-0.5 shrink-0" />
              <span>Full trace &amp; cost audit</span>
            </li>
            <li className="flex items-start gap-2">
              <IconCheck className="size-4 text-[#2dd4bf] mt-0.5 shrink-0" />
              <span>Human-gated delivery</span>
            </li>
          </ul>
        </div>

        <div className="flex items-center justify-between text-[12.5px] text-slate-400 relative z-10">
          <span>Self-hosted deployment</span>
          <span className="inline-flex items-center gap-1.5">
            <IconLock className="size-3.5" />
            EdDSA JWT · httpOnly refresh
          </span>
        </div>
      </div>

      {/* Right crisp authentication panel */}
      <div className="grid place-items-center p-6 sm:p-10">
        <div className="w-full max-w-[400px]">
          <div className="lg:hidden flex items-center gap-2.5 mb-8">
            <BrandMarkDark />
            <span className="text-[17px] font-[700] tracking-[-0.015em] text-ink">AgentHive</span>
          </div>

          <div className="bg-surface border border-border rounded-xl p-7 sm:p-8 shadow-[0_1px_2px_rgba(15,23,42,0.04),0_12px_32px_-16px_rgba(15,23,42,0.08)]">
            <div className="mb-6">
              <h1 className="text-[1.45rem] font-[700] tracking-[-0.02em] text-ink">Sign in</h1>
              <p className="mt-1 text-[13.5px] text-ink-secondary">
                Access your workspace and active agent runs.
              </p>
            </div>

            <form
              className="space-y-4"
              onSubmit={async (e) => {
                e.preventDefault();
                setBusy(true);
                setError(null);
                try {
                  await login(email, password);
                } catch (err) {
                  setError(err);
                } finally {
                  setBusy(false);
                }
              }}
            >
              <Field label="Work email">
                <input
                  className={inputClass}
                  type="email"
                  autoComplete="username"
                  placeholder="analyst@company.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  autoFocus
                />
              </Field>
              <Field label="Password">
                <input
                  className={inputClass}
                  type="password"
                  autoComplete="current-password"
                  placeholder="Enter your password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
              </Field>
              <ErrorNote error={error} />
              <Button type="submit" size="lg" disabled={busy} className="w-full mt-1">
                {busy ? "Signing in…" : "Sign in"}
              </Button>
            </form>
          </div>

          <p className="mt-5 text-center text-[12.5px] text-ink-muted">
            Accounts are provisioned by an administrator via{" "}
            <code className="px-1.5 py-0.5 rounded bg-slate-200/70 text-ink-secondary text-[11.5px]">
              agenthive-admin create-user
            </code>
          </p>
        </div>
      </div>
    </div>
  );
}
