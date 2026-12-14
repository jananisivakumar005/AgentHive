import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Button, ErrorNote, Loading, PageHeader, Section, fmtTime } from "../components/ui";
import { api } from "../lib/api";

interface Item { id: string; kind: string; created_at: string; expires_at: string | null; text: string }

export default function Memory() {
  const qc = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const q = useQuery({ queryKey: ["memory"], queryFn: () => api<Item[]>("/memory") });
  const del = useMutation({ mutationFn: (id: string) => api(`/memory/${id}`, { method: "DELETE" }), onSuccess: () => qc.invalidateQueries({ queryKey: ["memory"] }) });
  const erase = useMutation({
    mutationFn: () => api("/me/data", { method: "DELETE" }),
    onSuccess: () => { setConfirming(false); qc.invalidateQueries(); },
  });
  const items = q.data ?? [];

  return (
    <>
      <PageHeader title="Memory"
        lede="After a task succeeds, a short summary with personal details removed is kept for a limited time. The supervisor reads similar summaries when planning new tasks. You can delete any of them." />
      <ErrorNote error={q.error ?? del.error ?? erase.error} />
      <Section title="Stored summaries" aside={items.length ? `${items.length} stored` : undefined}>
        {q.isLoading ? <Loading /> : items.length ? (
          <ul className="divide-y divide-rule-soft">
            {items.map((m) => (
              <li key={m.id} className="py-4 grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto] items-start">
                <div className="min-w-0">
                  <p className="whitespace-pre-wrap max-w-[75ch]">{m.text}</p>
                  <p className="mt-1 text-[13px] text-graphite">Saved {fmtTime(m.created_at)}{m.expires_at ? `, deleted automatically ${fmtTime(m.expires_at)}` : ""}</p>
                </div>
                <Button variant="quiet" onClick={() => del.mutate(m.id)} disabled={del.isPending}>Delete</Button>
              </li>
            ))}
          </ul>
        ) : <p className="text-graphite">Nothing is stored. Summaries appear here after your first successful task.</p>}
      </Section>
      <Section title="Erase everything">
        <p className="max-w-[65ch] text-graphite">Permanently deletes your tasks, uploaded files, reports and stored summaries. Your account stays.</p>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          {confirming ? (
            <>
              <Button variant="danger" disabled={erase.isPending} onClick={() => erase.mutate()}>{erase.isPending ? "Erasing…" : "Yes, erase all my data"}</Button>
              <Button variant="quiet" onClick={() => setConfirming(false)}>Keep my data</Button>
            </>
          ) : <Button variant="danger" onClick={() => setConfirming(true)}>Erase all my data</Button>}
          {erase.isSuccess && <span className="text-good text-sm">All your data was erased.</span>}
        </div>
      </Section>
    </>
  );
}
