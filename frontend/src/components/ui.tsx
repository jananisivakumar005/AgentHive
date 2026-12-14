import type { ButtonHTMLAttributes, ReactNode } from "react";

/* ------------------------------------------------------------------ layout */

export function PageHeader({ title, lede, actions }: { title: ReactNode; lede?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4 pb-6">
      <div className="min-w-0 max-w-3xl">
        <h1 className="text-[1.75rem] leading-tight font-[650] tracking-[-0.015em]">{title}</h1>
        {lede && <p className="mt-1.5 text-graphite max-w-[65ch]">{lede}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </header>
  );
}

export function Section({ title, aside, children, className = "" }:
  { title: ReactNode; aside?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`border-t border-rule pt-4 pb-8 ${className}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-3 mb-3">
        <h2 className="text-[1.05rem] font-[650]">{title}</h2>
        {aside && <div className="text-sm text-graphite">{aside}</div>}
      </div>
      {children}
    </section>
  );
}

/** Label/value pairs, laid out as a responsive row. */
export function Facts({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="flex flex-wrap gap-x-8 gap-y-3">
      {items.map(([k, v]) => (
        <div key={k} className="min-w-0">
          <dt className="text-[13px] text-graphite">{k}</dt>
          <dd className="tnum font-medium">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/* ------------------------------------------------------------------ status */

type Tone = "good" | "bad" | "busy" | "wait" | "part" | "idle";

const TONE: Record<string, Tone> = {
  succeeded: "good", passed: "good", approved: "good", ok: "good", allow: "good", delivered: "good",
  failed: "bad", denied: "bad", rejected: "bad", block: "bad", error: "bad", timeout: "bad", dead: "bad",
  running: "busy", cancelling: "busy", leased: "busy",
  awaiting_approval: "wait", needs_approval: "wait", pending: "wait", partial: "part",
  needs_revision: "wait", warn: "wait", redact: "wait",
  queued: "idle", cancelled: "idle", skipped: "idle", expired: "idle",
};

const LABEL: Record<string, string> = {
  awaiting_approval: "Waiting for you",
  needs_approval: "Waiting for you",
  needs_revision: "Sent back",
  partial: "Partly done",
  block: "Blocked",
  warn: "Flagged",
  redact: "Redacted",
};

export const statusLabel = (v: string) => LABEL[v] ?? v.charAt(0).toUpperCase() + v.slice(1).replaceAll("_", " ");

/**
 * Status is always shape + text, never colour alone: a filled square for done,
 * a half-filled square for partial results, a breathing dot for live work, a
 * diamond for anything waiting on a person, a hollow square for idle states.
 */
export function Status({ value }: { value: string }) {
  const tone = TONE[value] ?? "idle";
  const mark = {
    good: <span className="size-2 bg-good" />,
    bad: <span className="size-2 bg-bad" />,
    busy: <span className="size-2 rounded-full bg-busy breathe" />,
    wait: <span className="size-2 rotate-45 bg-signal" />,
    part: <span className="size-2 border border-good bg-[linear-gradient(90deg,var(--color-good)_50%,transparent_50%)]" />,
    idle: <span className="size-2 border border-mist" />,
  }[tone];
  const text = { good: "text-ink", bad: "text-bad", busy: "text-busy", wait: "text-[#7a5210]", part: "text-ink", idle: "text-graphite" }[tone];
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap text-sm font-medium ${text}`}>
      <span aria-hidden className="inline-grid place-items-center size-3">{mark}</span>
      {statusLabel(value)}
    </span>
  );
}

/* ----------------------------------------------------------------- actions */

export function Button({ children, variant = "primary", className = "", ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "quiet" | "danger" }) {
  const styles = {
    primary: "bg-ink text-sheet hover:bg-[#24393f] disabled:bg-mist",
    quiet: "border border-rule bg-sheet text-ink hover:border-graphite disabled:text-mist",
    danger: "border border-bad/40 bg-sheet text-bad hover:bg-bad-wash",
  }[variant];
  return (
    <button {...rest}
      className={`inline-flex items-center justify-center gap-2 rounded-md px-3.5 h-9 text-sm font-medium disabled:cursor-not-allowed ${styles} ${className}`}>
      {children}
    </button>
  );
}

export const inputClass =
  "w-full rounded-md border border-rule px-3 py-2 text-[15px] placeholder:text-mist hover:border-mist focus:border-ink focus:outline-none";

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="block">
      <span className="block text-sm font-medium mb-1">{label}</span>
      {children}
      {hint && <span className="block text-[13px] text-graphite mt-1">{hint}</span>}
    </label>
  );
}

/* ------------------------------------------------------------------ tables */

export type Col = string | { label: string; num?: boolean };

export function Table({ head, rows, empty = "Nothing here yet." }: { head: Col[]; rows: ReactNode[][]; empty?: ReactNode }) {
  if (!rows.length) return <Empty>{empty}</Empty>;
  const cols = head.map((h) => (typeof h === "string" ? { label: h, num: false } : h));
  return (
    <div className="overflow-x-auto -mx-1 px-1">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b-[1.5px] border-ink">
            {cols.map((c, i) => (
              <th key={i} scope="col" className={`py-2 pr-5 last:pr-0 font-semibold whitespace-nowrap ${c.num ? "text-right" : "text-left"}`}>{c.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-rule-soft last:border-0 align-top hover:bg-sheet/60">
              {r.map((cell, j) => (
                <td key={j} className={`py-2.5 pr-5 last:pr-0 ${cols[j]?.num ? "text-right whitespace-nowrap" : ""}`}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* ---------------------------------------------------------------- feedback */

export function Empty({ children }: { children: ReactNode }) {
  return <p className="text-sm text-graphite py-2">{children}</p>;
}

export function Loading({ what = "Loading" }: { what?: string }) {
  return <p className="text-sm text-graphite py-8" role="status">{what}…</p>;
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  const msg = error instanceof Error ? error.message : String(error);
  return (
    <p role="alert" className="text-sm text-bad bg-bad-wash border-l-[3px] border-bad pl-3 pr-3 py-2 rounded-r-md">{msg}</p>
  );
}

export function Notice({ children, tone = "wait" }: { children: ReactNode; tone?: "wait" | "info" }) {
  const cls = tone === "wait" ? "bg-signal-wash border-signal text-[#5e3f0c]" : "bg-sheet border-busy text-ink";
  return <div className={`text-sm border-l-[3px] pl-3 pr-3 py-2 rounded-r-md ${cls}`}>{children}</div>;
}

/* -------------------------------------------------------------- formatting */

/** "business_analytics" -> "Business analytics"; keeps known acronyms upper-case. */
export const humanize = (s: string | null | undefined) =>
  !s ? "–" : s.replaceAll("_", " ").replace(/\b(pii|sql|url|mcp|llm|ssrf)\b/gi, (m) => m.toUpperCase()).replace(/^./, (c) => c.toUpperCase());

export const fmtUsd = (v: number | string | null | undefined) => {
  if (v == null) return "–";
  const n = Number(v);
  if (n === 0) return "$0";
  return n < 0.01 ? `$${n.toFixed(4)}` : `$${n.toFixed(2)}`;
};

const DT = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
export const fmtTime = (s: string | null | undefined) => (s ? DT.format(new Date(s)) : "–");
export const fmtNum = (v: number | null | undefined) => (v == null ? "–" : v.toLocaleString());
export const fmtMs = (ms: number | null | undefined) =>
  ms == null ? "–" : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)} s`;
export const fmtSec = (s: number | null | undefined) => (s == null ? "–" : fmtMs(Math.round(s * 1000)));
