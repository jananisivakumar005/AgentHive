import { useState } from "react";
import { Button, ErrorNote, Field, inputClass } from "../components/ui";
import { AGENTS } from "../lib/agents";
import { login } from "../lib/api";

/** Decorative preview of the run timeline: one lane per agent, staggered work. */
function LanePreview() {
  const spans: [number, number][] = [[0, 18], [16, 52], [50, 62], [20, 44], [64, 92], [6, 40]];
  return (
    <svg viewBox="0 0 100 66" className="w-full max-w-md" aria-hidden>
      {AGENTS.map((a, i) => {
        const [x0, x1] = spans[i];
        const y = 4 + i * 10.5;
        return (
          <g key={a.id}>
            <line x1="0" x2="100" y1={y + 2} y2={y + 2} stroke="#cbd1c9" strokeWidth="0.3" />
            <rect x={x0} y={y} width={x1 - x0} height="4" rx="1" fill={a.color} />
          </g>
        );
      })}
    </svg>
  );
}

export default function Login() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  return (
    <div className="min-h-screen grid lg:grid-cols-[1.1fr_1fr]">
      <div className="hidden lg:flex flex-col justify-between p-12 border-r border-rule">
        <p className="font-[700] text-lg tracking-[-0.01em]">AgentHive</p>
        <div>
          <LanePreview />
          <p className="mt-8 text-[1.6rem] leading-snug font-[600] tracking-[-0.015em] max-w-[22ch]">
            Hand a business question to a team of agents, and check every step they take.
          </p>
          <p className="mt-3 text-graphite max-w-[48ch]">
            Plans, tool calls, reviews and the evidence behind each figure are recorded. Nothing is sent outside without your approval.
          </p>
        </div>
        <p className="text-sm text-mist">Self-hosted. Your data stays on this server.</p>
      </div>
      <div className="grid place-items-center p-6">
        <form
          className="w-full max-w-sm space-y-5"
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setError(null);
            try { await login(email, password); } catch (err) { setError(err); } finally { setBusy(false); }
          }}
        >
          <h1 className="text-2xl font-[650] tracking-[-0.015em]">Sign in</h1>
          <Field label="Email">
            <input className={inputClass} type="email" autoComplete="username" value={email}
              onChange={(e) => setEmail(e.target.value)} required autoFocus />
          </Field>
          <Field label="Password">
            <input className={inputClass} type="password" autoComplete="current-password" value={password}
              onChange={(e) => setPassword(e.target.value)} required />
          </Field>
          <ErrorNote error={error} />
          <Button type="submit" disabled={busy} className="w-full h-10">{busy ? "Signing in…" : "Sign in"}</Button>
          <p className="text-[13px] text-graphite">Accounts are created by an administrator with <code>agenthive-admin create-user</code>.</p>
        </form>
      </div>
    </div>
  );
}
