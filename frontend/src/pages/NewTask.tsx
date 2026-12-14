import { useMutation, useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Button, ErrorNote, Field, PageHeader, inputClass } from "../components/ui";
import { api, ApiError } from "../lib/api";

interface FileRow { id: string; filename: string; size_bytes: number }

/** Starting points that match the seeded demo database and search fixtures. */
const EXAMPLES = [
  { label: "Compare two quarters", text: "Compare total revenue for the North region in Q2 2025 versus Q3 2025 and report the percentage change." },
  { label: "Explain a decline", text: "Analyse why North region revenue fell in H2 2025 using the sales database, and check external sources for possible causes." },
  { label: "Summarise news", text: "Search for news about electronics distribution problems in the northern region in 2025 and summarise what happened, with sources." },
];

const kb = (n: number) => (n < 1024 * 1024 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`);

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
    onSuccess: (f) => { files.refetch(); setSelected((s) => [...new Set([...s, f.id])]); },
  });
  const submit = useMutation({
    mutationFn: () => api<{ task_id: string; warnings: string[] }>("/tasks", {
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
  const blockedRules = submit.error instanceof ApiError
    ? ((submit.error.body as { rules?: string[] })?.rules ?? []) : [];
  const tooShort = objective.trim().length < 10;

  return (
    <>
      <PageHeader title="New task"
        lede="Describe the business question in your own words. A supervisor agent turns it into a plan, specialists do the work, and a critic checks each result against its evidence." />
      <form className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_320px]"
        onSubmit={(e) => { e.preventDefault(); submit.mutate(); }}>
        <div className="space-y-6">
          <Field label="What do you want to find out?" hint={`${objective.length} / 4000 characters`}>
            <textarea className={`${inputClass} min-h-48 text-[16px] leading-relaxed resize-y`} value={objective}
              onChange={(e) => setObjective(e.target.value)} maxLength={4000}
              placeholder="For example: which region's revenue dropped most between Q2 and Q3 2025, and why?" />
          </Field>
          {!objective && (
            <div>
              <p className="text-sm text-graphite mb-2">Or start from one of these:</p>
              <div className="flex flex-wrap gap-2">
                {EXAMPLES.map((x) => (
                  <button key={x.label} type="button" onClick={() => setObjective(x.text)}
                    className="h-8 px-3 rounded-md border border-rule text-sm hover:border-graphite">{x.label}</button>
                ))}
              </div>
            </div>
          )}
          <div className="flex flex-wrap items-center gap-4 pt-2">
            <Button type="submit" disabled={submit.isPending || tooShort} className="h-10 px-5">
              {submit.isPending ? "Starting…" : "Start task"}
            </Button>
            <span className="text-sm text-graphite">You can follow progress live and cancel at any time.</span>
          </div>
          <ErrorNote error={submit.error} />
          {blockedRules.length > 0 && (
            <p className="text-sm text-bad">Stopped by input checks: {blockedRules.join(", ").replaceAll("_", " ")}. Rephrase the request and try again.</p>
          )}
        </div>

        <aside className="space-y-8 lg:border-l lg:border-rule lg:pl-8">
          <div>
            <h2 className="font-[650] mb-1">Files</h2>
            <p className="text-[13px] text-graphite mb-3">CSV, XLSX or PDF. Selected files are available to the data analyst.</p>
            <input ref={fileInput} type="file" accept=".csv,.xlsx,.pdf" className="sr-only"
              onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); e.target.value = ""; }} />
            <Button type="button" variant="quiet" onClick={() => fileInput.current?.click()} disabled={upload.isPending}>
              {upload.isPending ? "Uploading…" : "Upload a file"}
            </Button>
            <div className="mt-2"><ErrorNote error={upload.error} /></div>
            <ul className="mt-3 divide-y divide-rule-soft">
              {(files.data ?? []).map((f) => (
                <li key={f.id}>
                  <label className="flex items-center gap-2.5 py-2 text-sm cursor-pointer">
                    <input type="checkbox" className="accent-ink size-4" checked={selected.includes(f.id)}
                      onChange={(e) => setSelected((s) => e.target.checked ? [...s, f.id] : s.filter((x) => x !== f.id))} />
                    <span className="truncate flex-1">{f.filename}</span>
                    <span className="text-mist tnum text-xs">{kb(f.size_bytes)}</span>
                  </label>
                </li>
              ))}
            </ul>
          </div>

          <div className="space-y-4">
            <h2 className="font-[650]">Options</h2>
            <label className="flex gap-2.5 text-sm cursor-pointer">
              <input type="checkbox" className="accent-ink size-4 mt-0.5" checked={deliver} onChange={(e) => setDeliver(e.target.checked)} />
              <span>Email the finished report<span className="block text-[13px] text-graphite">Nothing is sent until you approve it.</span></span>
            </label>
            {deliver && (
              <Field label="Recipient">
                <input className={inputClass} type="email" placeholder="name@company.com" required
                  value={recipient} onChange={(e) => setRecipient(e.target.value)} />
              </Field>
            )}
            <Field label="Spending limit (USD)" hint="Optional. The server's own limit still applies.">
              <input className={`${inputClass} max-w-36`} type="number" step="0.01" min="0" inputMode="decimal"
                value={maxCost} onChange={(e) => setMaxCost(e.target.value)} />
            </Field>
          </div>
        </aside>
      </form>
    </>
  );
}
