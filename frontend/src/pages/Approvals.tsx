import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import {
  IconCheck,
  IconChevronRight,
  IconClock,
  IconShieldCheck,
  IconX,
} from "../components/Icons";
import {
  Button,
  Empty,
  ErrorNote,
  MetricStrip,
  PageHeader,
  Section,
  SkeletonTable,
  Status,
  Table,
  fmtTime,
  inputClass,
} from "../components/ui";
import { api } from "../lib/api";
import type { Approval } from "../lib/types";

const ACTION_LABEL: Record<string, string> = {
  deliver_report: "External report delivery (email)",
  send_notification: "Send external notification",
};
const actionLabel = (a: string) =>
  ACTION_LABEL[a] ?? a.charAt(0).toUpperCase() + a.slice(1).replaceAll("_", " ");

function expiresIn(iso: string) {
  const mins = Math.round((new Date(iso).getTime() - Date.now()) / 60000);
  if (mins <= 0) return "Expiring now";
  if (mins < 60) return `Expires in ${mins} min`;
  return `Expires in ${Math.round(mins / 60)} h`;
}

export default function Approvals() {
  const qc = useQueryClient();
  const [reason, setReason] = useState<Record<string, string>>({});
  const [lastDecision, setLastDecision] = useState<{ action: string; decision: "approve" | "deny" } | null>(null);

  const q = useQuery({
    queryKey: ["approvals"],
    queryFn: () => api<Approval[]>("/approvals"),
    refetchInterval: 5000,
  });

  const decide = useMutation({
    mutationFn: ({ id, decision }: { id: string; decision: "approve" | "deny"; action: string }) =>
      api(`/approvals/${id}`, {
        method: "POST",
        body: JSON.stringify({ decision, reason: reason[id] || null }),
      }),
    onSuccess: (_data, vars) => {
      setLastDecision({ action: vars.action, decision: vars.decision });
      qc.invalidateQueries({ queryKey: ["approvals"] });
    },
  });

  const all = q.data ?? [];
  const pending = all.filter((a) => a.status === "pending");
  const past = all.filter((a) => a.status !== "pending");
  const approvedCount = past.filter((a) => a.status === "approved").length;
  const deniedCount = past.filter((a) => a.status === "denied").length;

  return (
    <>
      <PageHeader
        eyebrow="Human-in-the-loop"
        title="Approvals"
        lede="Sensitive external actions pause the LangGraph workflow until an authorized reviewer approves or denies them. The notification server independently re-verifies the approval and payload digest."
      />

      <div className="space-y-4 mb-6">
        <ErrorNote error={q.error ?? decide.error} />
        {lastDecision && (
          <div className="flex items-center justify-between gap-3 px-4 py-2.5 rounded-lg bg-good-wash border border-good-border text-[13.5px] text-good-ink">
            <span className="inline-flex items-center gap-2">
              <IconCheck className="size-4 text-good" />
              Decision recorded:{" "}
              <strong>{lastDecision.decision === "approve" ? "Approved" : "Denied"}</strong>{" "}
              ({actionLabel(lastDecision.action)}). Workflow resume has been queued.
            </span>
            <button
              type="button"
              onClick={() => setLastDecision(null)}
              className="text-good-ink/70 hover:text-good-ink cursor-pointer"
              aria-label="Dismiss confirmation"
            >
              <IconX className="size-4" />
            </button>
          </div>
        )}
      </div>

      {q.isLoading ? (
        <SkeletonTable rows={4} />
      ) : (
        <div className="space-y-6">
          <MetricStrip
            items={[
              {
                label: "Pending review",
                value: pending.length,
                accent: pending.length > 0 ? "wait" : "default",
                sub: pending.length > 0 ? "Action required" : "Queue clear",
              },
              { label: "Approved", value: approvedCount, accent: approvedCount ? "good" : "default" },
              { label: "Denied", value: deniedCount, accent: deniedCount ? "bad" : "default" },
              { label: "Expired", value: past.filter((a) => a.status === "expired").length },
              { label: "Total decisions", value: all.length },
            ]}
          />

          <Section
            title={pending.length ? `Waiting for your decision (${pending.length})` : "Pending queue"}
            description="Review the target action, justification, and linked execution before releasing."
          >
            {pending.length ? (
              <ul className="space-y-4">
                {pending.map((a) => (
                  <li
                    key={a.id}
                    className="relative bg-surface border border-signal-border rounded-lg overflow-hidden shadow-[0_1px_2px_rgba(15,23,42,0.04)]"
                  >
                    <div className="absolute inset-y-0 left-0 w-1.5 bg-signal" aria-hidden />
                    <div className="p-5 pl-6">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div>
                          <div className="flex flex-wrap items-center gap-2.5">
                            <Status value="pending" />
                            <h3 className="font-[650] text-[1.02rem] text-ink">
                              {actionLabel(a.action)}
                            </h3>
                          </div>
                          <p className="mt-2 text-[14px] text-ink-secondary max-w-[74ch] leading-relaxed">
                            {a.justification}
                          </p>
                        </div>
                        <span className="inline-flex items-center gap-1.5 text-[12px] font-medium px-2.5 py-1 rounded-md bg-signal-wash border border-signal-border text-signal-ink shrink-0">
                          <IconClock className="size-3.5" />
                          {expiresIn(a.expires_at)}
                        </span>
                      </div>

                      <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-[12.5px] text-ink-muted">
                        <span>Requested {fmtTime(a.created_at)}</span>
                        <span className="tnum">ID {a.id.slice(0, 8)}</span>
                        <Link
                          className="inline-flex items-center gap-0.5 text-accent-hover font-medium hover:underline underline-offset-2"
                          to={`/tasks/${a.execution_id}`}
                        >
                          Inspect task trace
                          <IconChevronRight className="size-3.5" />
                        </Link>
                      </div>

                      <div className="mt-4 pt-4 border-t border-rule-soft flex flex-col sm:flex-row gap-2.5 sm:items-center">
                        <input
                          className={`${inputClass} flex-1 h-9 py-0`}
                          placeholder="Audit note or reason (optional)"
                          aria-label="Reason"
                          value={reason[a.id] ?? ""}
                          onChange={(e) => setReason({ ...reason, [a.id]: e.target.value })}
                        />
                        <div className="flex items-center gap-2 shrink-0">
                          <Button
                            variant="danger"
                            disabled={decide.isPending}
                            onClick={() => decide.mutate({ id: a.id, decision: "deny", action: a.action })}
                          >
                            <IconX className="size-3.5" />
                            Deny
                          </Button>
                          <Button
                            variant="accent"
                            disabled={decide.isPending}
                            onClick={() => decide.mutate({ id: a.id, decision: "approve", action: a.action })}
                          >
                            <IconCheck className="size-3.5" />
                            Approve &amp; resume
                          </Button>
                        </div>
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <Empty
                icon={<IconShieldCheck className="size-5 text-good" />}
                title="All caught up"
              >
                No agents are currently waiting for external-action approval. Requests expire automatically if left undecided.
              </Empty>
            )}
          </Section>

          <Section title="Decision history">
            <Table
              head={["Action", "Outcome", "Task", "Audit note", { label: "Decided", num: true }]}
              rows={past.map((a) => [
                <span key="a" className="font-medium text-ink">
                  {actionLabel(a.action)}
                </span>,
                <Status key="s" value={a.status} />,
                <Link
                  key="t"
                  to={`/tasks/${a.execution_id}`}
                  className="text-accent-hover hover:underline underline-offset-2 tnum text-[13px]"
                >
                  {a.execution_id.slice(0, 8)}
                </Link>,
                <span key="r" className="text-ink-secondary">
                  {a.reason || <span className="text-ink-muted">–</span>}
                </span>,
                <span key="d" className="text-ink-muted">
                  {fmtTime(a.decided_at)}
                </span>,
              ])}
              empty="No historical decisions recorded yet."
            />
          </Section>
        </div>
      )}
    </>
  );
}
