import { useMutation, useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  IconFile,
  IconShieldCheck,
  IconSpark,
  IconUpload,
} from "../components/Icons";
import { Button, ErrorNote, Field, PageHeader, Panel, inputClass } from "../components/ui";
import { AGENTS } from "../lib/agents";
import { api, ApiError } from "../lib/api";

interface FileRow {
  id: string;
  filename: string;
  size_bytes: number;
}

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

const kb = (n: number) =>
  n < 1024 * 1024 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;

export default function NewTask() {
  const nav = useNavigate();
  const fileInput = useRef<HTMLInputElement>(null);
  const [objective, setObjective] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [deliver, setDeliver] = useState(false);
  const [recipient, setRecipient] = useState("");
  const [maxCost, setMaxCost] = useState("");

  const files = useQuery({ queryKey: ["files"], queryFn: () => api<FileRow[]>("/files") });
  const upload = useMutation({
    mutationFn: (f: File) => {
      const fd = new FormData();
      fd.append("file", f);
      return api<FileRow>("/files", { method: "POST", body: fd });
    },
    onSuccess: (f) => {
      files.refetch();
      setSelected((s) => [...new Set([...s, f.id])]);
    },
  });
  const submit = useMutation({
    mutationFn: () =>
      api<{ task_id: string; warnings: string[] }>("/tasks", {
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

  const blockedRules =
    submit.error instanceof ApiError
      ? ((submit.error.body as { rules?: string[] })?.rules ?? [])
      : [];
  const tooShort = objective.trim().length < 10;

  return (
    <>
      <PageHeader
        eyebrow="Composer"
        title="New task"
        lede="Describe your business question in plain English. The supervisor builds a validated plan, specialist agents execute via scoped MCP tools, and the critic verifies every figure."
      />

      <form
        className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px] items-start"
        onSubmit={(e) => {
          e.preventDefault();
          submit.mutate();
        }}
      >
        {/* Left main prompt canvas */}
        <div className="space-y-5">
          <Panel className="p-5 sm:p-6">
            <Field
              label="Business objective"
              hint={
                <span className="flex items-center justify-between">
                  <span>Be specific about time periods, regions, or metrics when known.</span>
                  <span className="tnum">{objective.length} / 4000</span>
                </span>
              }
            >
              <textarea
                className={`${inputClass} min-h-52 text-[15px] leading-relaxed resize-y`}
                value={objective}
                onChange={(e) => setObjective(e.target.value)}
                maxLength={4000}
                placeholder="For example: which region's revenue dropped most between Q2 and Q3 2025, and what internal or external factors explain it?"
              />
            </Field>

            <div className="mt-5 pt-5 border-t border-rule-soft">
              <div className="flex items-center gap-1.5 text-[12px] font-semibold uppercase tracking-[0.05em] text-ink-muted mb-3">
                <IconSpark className="size-3.5 text-accent" />
                Starter templates
              </div>
              <div className="grid sm:grid-cols-3 gap-2.5">
                {EXAMPLES.map((x) => (
                  <button
                    key={x.label}
                    type="button"
                    onClick={() => setObjective(x.text)}
                    className="text-left p-3 rounded-lg border border-border bg-surface-subtle hover:bg-accent-wash/60 hover:border-accent-border transition-colors cursor-pointer group"
                  >
                    <div className="text-[11px] font-semibold text-accent-hover uppercase tracking-[0.04em]">
                      {x.tag}
                    </div>
                    <div className="text-[13.5px] font-semibold text-ink mt-1 group-hover:text-navy-900">
                      {x.label}
                    </div>
                    <div className="text-[12px] text-ink-muted mt-1 line-clamp-2">{x.text}</div>
                  </button>
                ))}
              </div>
            </div>

            <div className="mt-6 pt-5 border-t border-rule-soft flex flex-wrap items-center justify-between gap-4">
              <div className="flex items-center gap-2 text-[12.5px] text-ink-muted">
                <IconShieldCheck className="size-4 text-accent" />
                Live trace, budget cap, and cancel available during execution.
              </div>
              <Button
                type="submit"
                size="lg"
                variant="accent"
                disabled={submit.isPending || tooShort}
              >
                {submit.isPending ? "Starting…" : "Run task"}
              </Button>
            </div>
          </Panel>

          <ErrorNote error={submit.error} />
          {blockedRules.length > 0 && (
            <div className="text-[13px] text-bad-ink bg-bad-wash border border-bad-border rounded-lg px-4 py-3">
              <strong>Blocked by input guardrails:</strong>{" "}
              {blockedRules.join(", ").replaceAll("_", " ")}. Rephrase the request and try again.
            </div>
          )}

          {/* Subtle pipeline hint */}
          <div className="px-1 flex flex-wrap items-center gap-x-5 gap-y-2 text-[12px] text-ink-muted">
            <span className="font-semibold text-ink-secondary">Available agents:</span>
            {AGENTS.filter((a) => ["database", "data_analyst", "research", "critic"].includes(a.id)).map(
              (a) => (
                <span key={a.id} className="inline-flex items-center gap-1.5">
                  <span className="size-2 rounded-[2px]" style={{ background: a.color }} />
                  {a.label}
                </span>
              ),
            )}
          </div>
        </div>

        {/* Right context & execution controls */}
        <aside className="space-y-4">
          <Panel className="p-5">
            <div className="flex items-center justify-between mb-1">
              <h2 className="text-[14px] font-[650] text-ink">Attached files</h2>
              {selected.length > 0 && (
                <span className="tnum text-[11.5px] font-semibold px-2 py-0.5 rounded-full bg-accent-wash border border-accent-border text-accent-hover">
                  {selected.length} selected
                </span>
              )}
            </div>
            <p className="text-[12.5px] text-ink-muted mb-3">
              CSV, XLSX, or PDF files exposed to the Data analyst agent.
            </p>

            <input
              ref={fileInput}
              type="file"
              accept=".csv,.xlsx,.pdf"
              className="sr-only"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) upload.mutate(f);
                e.target.value = "";
              }}
            />
            <button
              type="button"
              onClick={() => fileInput.current?.click()}
              disabled={upload.isPending}
              className="w-full py-3.5 px-4 rounded-lg border border-dashed border-border-strong bg-surface-subtle hover:bg-accent-wash/40 hover:border-accent transition-colors text-center cursor-pointer disabled:opacity-50"
            >
              <IconUpload className="size-4 text-ink-secondary mx-auto mb-1" />
              <div className="text-[13px] font-medium text-ink">
                {upload.isPending ? "Uploading…" : "Upload CSV, XLSX, or PDF"}
              </div>
              <div className="text-[11.5px] text-ink-muted mt-0.5">
                Content-sniffed &amp; owner-scoped
              </div>
            </button>

            <div className="mt-2">
              <ErrorNote error={upload.error} />
            </div>

            {(files.data ?? []).length > 0 && (
              <ul className="mt-3 divide-y divide-rule-soft max-h-56 overflow-y-auto thin-scroll">
                {(files.data ?? []).map((f) => {
                  const checked = selected.includes(f.id);
                  return (
                    <li key={f.id}>
                      <label
                        className={`flex items-center gap-2.5 py-2 px-1.5 rounded cursor-pointer transition-colors ${
                          checked ? "bg-accent-wash/60" : "hover:bg-surface-subtle"
                        }`}
                      >
                        <input
                          type="checkbox"
                          className="accent-[#0d9488] size-4 shrink-0"
                          checked={checked}
                          onChange={(e) =>
                            setSelected((s) =>
                              e.target.checked ? [...s, f.id] : s.filter((x) => x !== f.id),
                            )
                          }
                        />
                        <IconFile className="size-3.5 text-ink-muted shrink-0" />
                        <span className="truncate flex-1 text-[13px] text-ink font-medium">
                          {f.filename}
                        </span>
                        <span className="text-ink-muted tnum text-[11.5px] shrink-0">
                          {kb(f.size_bytes)}
                        </span>
                      </label>
                    </li>
                  );
                })}
              </ul>
            )}
          </Panel>

          <Panel className="p-5 space-y-4">
            <h2 className="text-[14px] font-[650] text-ink">Governance &amp; limits</h2>

            <label
              className={`flex gap-3 p-3 rounded-lg border cursor-pointer transition-colors ${
                deliver
                  ? "border-signal-border bg-signal-wash"
                  : "border-border bg-surface-subtle hover:border-border-strong"
              }`}
            >
              <input
                type="checkbox"
                className="accent-[#d97706] size-4 mt-0.5 shrink-0"
                checked={deliver}
                onChange={(e) => setDeliver(e.target.checked)}
              />
              <span className="text-[13px]">
                <span className="font-semibold text-ink block">Email finished report</span>
                <span className="block text-[12px] text-ink-secondary mt-0.5">
                  Pauses for human approval before leaving the platform.
                </span>
              </span>
            </label>

            {deliver && (
              <Field label="Recipient email">
                <input
                  className={inputClass}
                  type="email"
                  placeholder="executive@company.com"
                  required
                  value={recipient}
                  onChange={(e) => setRecipient(e.target.value)}
                />
              </Field>
            )}

            <Field
              label="Spending cap (USD)"
              hint="Optional override. Server hard budget always applies."
            >
              <div className="relative">
                <span className="absolute left-3 top-1/2 -translate-y-1/2 text-[13.5px] text-ink-muted">
                  $
                </span>
                <input
                  className={`${inputClass} pl-7 tnum`}
                  type="number"
                  step="0.01"
                  min="0"
                  placeholder="Default server cap"
                  inputMode="decimal"
                  value={maxCost}
                  onChange={(e) => setMaxCost(e.target.value)}
                />
              </div>
            </Field>
          </Panel>
        </aside>
      </form>
    </>
  );
}
