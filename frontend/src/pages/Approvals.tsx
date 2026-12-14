import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Button, ErrorNote, Loading, PageHeader, Section, Status, Table, fmtTime, inputClass } from "../components/ui";
import { api } from "../lib/api";
import type { Approval } from "../lib/types";

const ACTION_LABEL: Record<string, string> = {
  deliver_report: "Send the report by email",
  send_notification: "Send a notification",
};
const actionLabel = (a: string) => ACTION_LABEL[a] ?? a.charAt(0).toUpperCase() + a.slice(1).replaceAll("_", " ");

function expiresIn(iso: string) {
  const mins = Math.round((new Date(iso).getTime() - Date.now()) / 60000);
  if (mins <= 0) return "Expires now";
  if (mins < 60) return `Expires in ${mins} min`;
  return `Expires in ${Math.round(mins / 60)} h`;
}

export default function Approvals() {
  const qc = useQueryClient();
  const [reason, setReason] = useState<Record<string, string>>({});
  const q = useQuery({ queryKey: ["approvals"], queryFn: () => api<Approval[]>("/approvals"), refetchInterval: 5000 });
  const decide = useMutation({
    mutationFn: ({ id, decision }: { id: string; decision: "approve" | "deny" }) =>
      api(`/approvals/${id}`, { method: "POST", body: JSON.stringify({ decision, reason: reason[id] || null }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["approvals"] }),
  });
  const pending = (q.data ?? []).filter((a) => a.status === "pending");
  const past = (q.data ?? []).filter((a) => a.status !== "pending");

  return (
    <>
      <PageHeader title="Approvals"
        lede="Agents stop and ask before anything leaves the system. The task resumes as soon as you decide; if nobody decides, the request expires and the action is skipped." />
      <ErrorNote error={q.error ?? decide.error} />
      {q.isLoading ? <Loading /> : (
        <>
          <Section title={pending.length ? `Waiting for you (${pending.length})` : "Waiting for you"}>
            {pending.length ? (
              <ul className="space-y-4">
                {pending.map((a) => (
                  <li key={a.id} className="border-l-[3px] border-signal bg-sheet rounded-r-md px-5 py-4">
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <h3 className="font-[650] text-[1.05rem]">{actionLabel(a.action)}</h3>
                      <span className="text-sm text-graphite">{expiresIn(a.expires_at)}</span>
                    </div>
                    <p className="mt-1.5 max-w-[70ch]">{a.justification}</p>
                    <p className="mt-1 text-sm text-graphite">
                      Requested {fmtTime(a.created_at)} by <Link className="underline underline-offset-2 text-ink" to={`/tasks/${a.execution_id}`}>this task</Link>
                    </p>
                    <div className="mt-4 flex flex-wrap gap-2 items-center">
                      <input className={`${inputClass} flex-1 min-w-56 h-9 py-0`} placeholder="Note for the record (optional)"
                        aria-label="Reason" value={reason[a.id] ?? ""} onChange={(e) => setReason({ ...reason, [a.id]: e.target.value })} />
                      <Button disabled={decide.isPending} onClick={() => decide.mutate({ id: a.id, decision: "approve" })}>Approve</Button>
                      <Button variant="danger" disabled={decide.isPending} onClick={() => decide.mutate({ id: a.id, decision: "deny" })}>Deny</Button>
                    </div>
                  </li>
                ))}
              </ul>
            ) : <p className="text-graphite">Nothing needs a decision right now.</p>}
          </Section>
          <Section title="Decided">
            <Table head={["Action", "Outcome", "Note", { label: "Decided", num: true }]}
              rows={past.map((a) => [actionLabel(a.action), <Status key="s" value={a.status} />,
                <span key="r" className="text-graphite">{a.reason ?? ""}</span>, fmtTime(a.decided_at)])}
              empty="No decisions yet." />
          </Section>
        </>
      )}
    </>
  );
}
