import type { ButtonHTMLAttributes, ReactNode } from "react";
import { IconAlertTriangle } from "./Icons";

/* ------------------------------------------------------------------ layout */

export function PageHeader({
  title,
  eyebrow,
  lede,
  actions,
}: {
  title: ReactNode;
  eyebrow?: ReactNode;
  lede?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4 pb-6 mb-6 border-b border-border">
      <div className="min-w-0 max-w-3xl">
        {eyebrow && (
          <div className="text-[11.5px] font-semibold uppercase tracking-[0.07em] text-accent-hover mb-1.5">
            {eyebrow}
          </div>
        )}
        <h1 className="text-[1.65rem] leading-[1.18] font-[700] tracking-[-0.022em] text-ink">
          {title}
        </h1>
        {lede && (
          <p className="mt-1.5 text-[14.5px] text-ink-secondary max-w-[66ch] leading-relaxed">
            {lede}
          </p>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
    </header>
  );
}

export function Section({
  title,
  description,
  aside,
  children,
  className = "",
}: {
  title: ReactNode;
  description?: ReactNode;
  aside?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`py-6 border-t border-border first:border-t-0 first:pt-0 ${className}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-3 mb-4">
        <div>
          <h2 className="text-[0.98rem] font-[650] tracking-[-0.01em] text-ink">{title}</h2>
          {description && <p className="text-[13px] text-ink-muted mt-0.5">{description}</p>}
        </div>
        {aside && <div className="text-[13px] text-ink-secondary">{aside}</div>}
      </div>
      {children}
    </section>
  );
}

/** Crisp horizontal KPI strip separated by single hairline rules (no box soup). */
export function MetricStrip({
  items,
}: {
  items: { label: string; value: ReactNode; sub?: ReactNode; accent?: "default" | "accent" | "bad" | "wait" | "good" }[];
}) {
  const tone = {
    default: "text-ink",
    accent: "text-accent-hover",
    bad: "text-bad",
    wait: "text-signal-ink",
    good: "text-good-ink",
  };
  return (
    <dl className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 bg-surface border border-border rounded-lg overflow-hidden divide-x divide-y lg:divide-y-0 divide-border">
      {items.map((item) => (
        <div key={item.label} className="px-4 py-3.5 min-w-0">
          <dt className="text-[12px] font-medium text-ink-muted truncate">{item.label}</dt>
          <dd className={`tnum mt-1 text-[1.35rem] leading-tight font-[650] tracking-[-0.02em] ${tone[item.accent ?? "default"]}`}>
            {item.value}
          </dd>
          {item.sub && <div className="mt-1 text-[12px] text-ink-muted truncate">{item.sub}</div>}
        </div>
      ))}
    </dl>
  );
}

/** Compact label/value facts row. */
export function Facts({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="flex flex-wrap gap-x-7 gap-y-3">
      {items.map(([k, v]) => (
        <div key={k} className="min-w-0">
          <dt className="text-[11.5px] font-medium uppercase tracking-[0.04em] text-ink-muted">{k}</dt>
          <dd className="tnum mt-0.5 text-[14px] font-semibold text-ink">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Raised surface panel used purposefully (reports, chart frames, modals). */
export function Panel({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <div className={`bg-surface border border-border rounded-lg ${className}`}>{children}</div>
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

export const statusLabel = (v: string) =>
  LABEL[v] ?? v.charAt(0).toUpperCase() + v.slice(1).replaceAll("_", " ");

/**
 * Status pill: always shape + color + text (accessible, never colour alone).
 */
export function Status({ value }: { value: string }) {
  const tone = TONE[value] ?? "idle";
  const pill = {
    good: "bg-good-wash text-good-ink border-good-border",
    bad: "bg-bad-wash text-bad-ink border-bad-border",
    busy: "bg-busy-wash text-busy-ink border-busy-border",
    wait: "bg-signal-wash text-signal-ink border-signal-border",
    part: "bg-good-wash/70 text-ink border-good-border",
    idle: "bg-surface-subtle text-ink-secondary border-border",
  }[tone];
  const mark = {
    good: <span className="size-1.5 rounded-[2px] bg-good" />,
    bad: <span className="size-1.5 rounded-[2px] bg-bad" />,
    busy: <span className="size-1.5 rounded-full bg-busy breathe" />,
    wait: <span className="size-1.5 rotate-45 bg-signal" />,
    part: (
      <span className="size-2 border border-good rounded-[1px] bg-[linear-gradient(90deg,var(--color-good)_50%,transparent_50%)]" />
    ),
    idle: <span className="size-1.5 rounded-[2px] border border-ink-muted" />,
  }[tone];
  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border px-2 py-0.5 text-[12px] font-medium leading-[1.35] ${pill}`}
    >
      <span aria-hidden className="inline-grid place-items-center size-2.5 shrink-0">
        {mark}
      </span>
      {statusLabel(value)}
    </span>
  );
}

/* ----------------------------------------------------------------- actions */

export function Button({
  children,
  variant = "primary",
  size = "md",
  className = "",
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "accent" | "quiet" | "danger" | "ghost";
  size?: "sm" | "md" | "lg";
}) {
  const styles = {
    primary:
      "bg-navy-900 text-white border border-navy-900 hover:bg-navy-800 active:bg-navy-950 disabled:bg-slate-300 disabled:border-slate-300 disabled:text-slate-500",
    accent:
      "bg-accent text-white border border-accent hover:bg-accent-hover disabled:opacity-50",
    quiet:
      "bg-surface text-ink border border-border-strong hover:bg-surface-subtle hover:border-slate-400 disabled:text-ink-muted disabled:bg-surface-subtle",
    danger:
      "bg-surface text-bad border border-bad/40 hover:bg-bad-wash hover:border-bad/60 disabled:opacity-50",
    ghost:
      "bg-transparent text-ink-secondary border border-transparent hover:bg-slate-200/60 hover:text-ink disabled:opacity-40",
  }[variant];
  const sizes = {
    sm: "h-8 px-2.5 text-[13px] rounded-md",
    md: "h-9 px-3.5 text-[13.5px] rounded-md",
    lg: "h-10 px-4.5 text-[14px] rounded-md",
  }[size];
  return (
    <button
      {...rest}
      className={`inline-flex items-center justify-center gap-1.5 font-medium transition-colors duration-150 cursor-pointer disabled:cursor-not-allowed ${styles} ${sizes} ${className}`}
    >
      {children}
    </button>
  );
}

export const inputClass =
  "w-full rounded-md border border-border-strong bg-surface px-3 py-2 text-[14px] text-ink placeholder:text-ink-muted transition-colors hover:border-slate-400 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/15";

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: ReactNode;
  children: ReactNode;
}) {
  return (
    <label className="block">
      <span className="block text-[13px] font-medium text-ink mb-1.5">{label}</span>
      {children}
      {hint && <span className="block text-[12px] text-ink-muted mt-1">{hint}</span>}
    </label>
  );
}

/* ------------------------------------------------------------------ tables */

export type Col = string | { label: string; num?: boolean; className?: string };

export function Table({
  head,
  rows,
  empty = "Nothing here yet.",
  compact = false,
}: {
  head: Col[];
  rows: ReactNode[][];
  empty?: ReactNode;
  compact?: boolean;
}) {
  if (!rows.length) return <Empty>{empty}</Empty>;
  const cols = head.map((h) =>
    typeof h === "string" ? { label: h, num: false, className: "" } : { className: "", ...h },
  );
  return (
    <div className="bg-surface border border-border rounded-lg overflow-hidden">
      <div className="overflow-x-auto thin-scroll">
        <table className="w-full text-[13.5px]">
          <thead>
            <tr className="bg-surface-subtle border-b border-border">
              {cols.map((c, i) => (
                <th
                  key={i}
                  scope="col"
                  className={`${compact ? "py-2 px-3" : "py-2.5 px-4"} text-[11.5px] font-semibold uppercase tracking-[0.04em] text-ink-muted whitespace-nowrap ${c.num ? "text-right" : "text-left"} ${c.className}`}
                >
                  {c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-rule-soft">
            {rows.map((r, i) => (
              <tr key={i} className="align-top transition-colors hover:bg-surface-subtle/90">
                {r.map((cell, j) => (
                  <td
                    key={j}
                    className={`${compact ? "py-2 px-3" : "py-3 px-4"} ${cols[j]?.num ? "text-right whitespace-nowrap tnum" : ""}`}
                  >
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- feedback */

export function Empty({
  icon,
  title,
  children,
  action,
}: {
  icon?: ReactNode;
  title?: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="bg-surface border border-dashed border-border-strong rounded-lg px-6 py-10 text-center">
      {icon && (
        <div className="mx-auto mb-3 size-10 rounded-full bg-surface-subtle border border-border grid place-items-center text-ink-muted">
          {icon}
        </div>
      )}
      {title && <p className="text-[14.5px] font-semibold text-ink mb-1">{title}</p>}
      <p className="text-[13.5px] text-ink-secondary max-w-md mx-auto">{children}</p>
      {action && <div className="mt-4 flex justify-center">{action}</div>}
    </div>
  );
}

export function Skeleton({ className = "h-4 w-full" }: { className?: string }) {
  return <div aria-hidden className={`skeleton rounded ${className}`} />;
}

export function SkeletonStrip({ count = 5 }: { count?: number }) {
  return (
    <div
      aria-busy="true"
      aria-label="Loading metrics"
      className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 bg-surface border border-border rounded-lg divide-x divide-y lg:divide-y-0 divide-border"
    >
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="px-4 py-3.5 space-y-2">
          <Skeleton className="h-3 w-20" />
          <Skeleton className="h-6 w-24" />
        </div>
      ))}
    </div>
  );
}

export function SkeletonTable({ rows = 5 }: { rows?: number }) {
  return (
    <div
      aria-busy="true"
      aria-label="Loading data"
      className="bg-surface border border-border rounded-lg divide-y divide-rule-soft overflow-hidden"
    >
      <div className="bg-surface-subtle px-4 py-3 flex gap-6">
        <Skeleton className="h-3 w-36" />
        <Skeleton className="h-3 w-20" />
        <Skeleton className="h-3 w-24 ml-auto" />
      </div>
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="px-4 py-3.5 flex items-center gap-6">
          <Skeleton className="h-4 w-[45%]" />
          <Skeleton className="h-5 w-20 rounded-md" />
          <Skeleton className="h-4 w-16 ml-auto" />
        </div>
      ))}
    </div>
  );
}

export function Loading({ what = "Loading" }: { what?: string }) {
  return (
    <div role="status" aria-live="polite" className="py-6 space-y-4">
      <span className="sr-only">{what}…</span>
      <SkeletonStrip count={4} />
      <SkeletonTable rows={4} />
    </div>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  const msg = error instanceof Error ? error.message : String(error);
  return (
    <div
      role="alert"
      className="flex items-start gap-2.5 text-[13.5px] text-bad-ink bg-bad-wash border border-bad-border px-3.5 py-2.5 rounded-lg"
    >
      <IconAlertTriangle className="size-4 text-bad mt-0.5 shrink-0" />
      <span>{msg}</span>
    </div>
  );
}

export function Notice({
  children,
  tone = "wait",
}: {
  children: ReactNode;
  tone?: "wait" | "info" | "good";
}) {
  const cls = {
    wait: "bg-signal-wash border-signal-border text-signal-ink",
    info: "bg-busy-wash border-busy-border text-busy-ink",
    good: "bg-good-wash border-good-border text-good-ink",
  }[tone];
  const bar = {
    wait: "bg-signal",
    info: "bg-busy",
    good: "bg-good",
  }[tone];
  return (
    <div className={`relative flex items-start gap-3 text-[13.5px] border rounded-lg pl-4 pr-3.5 py-2.5 overflow-hidden ${cls}`}>
      <span aria-hidden className={`absolute inset-y-0 left-0 w-1 ${bar}`} />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}

/* -------------------------------------------------------------- formatting */

/** "business_analytics" -> "Business analytics"; keeps known acronyms upper-case. */
export const humanize = (s: string | null | undefined) =>
  !s
    ? "–"
    : s
        .replaceAll("_", " ")
        .replace(/\b(pii|sql|url|mcp|llm|ssrf)\b/gi, (m) => m.toUpperCase())
        .replace(/^./, (c) => c.toUpperCase());

export const fmtUsd = (v: number | string | null | undefined) => {
  if (v == null) return "–";
  const n = Number(v);
  if (n === 0) return "$0";
  return n < 0.01 ? `$${n.toFixed(4)}` : `$${n.toFixed(2)}`;
};

const DT = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});
export const fmtTime = (s: string | null | undefined) => (s ? DT.format(new Date(s)) : "–");
export const fmtNum = (v: number | null | undefined) => (v == null ? "–" : v.toLocaleString());
export const fmtMs = (ms: number | null | undefined) =>
  ms == null ? "–" : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)} s`;
export const fmtSec = (s: number | null | undefined) =>
  s == null ? "–" : fmtMs(Math.round(s * 1000));
