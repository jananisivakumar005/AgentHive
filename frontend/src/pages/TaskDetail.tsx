import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { RunTimeline } from "../components/RunTimeline";
import { Button, ErrorNote, Facts, Loading, Notice, Section, Status, Table, fmtMs, fmtNum, fmtTime, fmtUsd, humanize } from "../components/ui";
import { ARM_LABEL, agentColor, agentLabel } from "../lib/agents";
import { api, download } from "../lib/api";
import { streamEvents } from "../lib/sse";
import type { ProgressEvent, TaskDetail as Detail, Trace } from "../lib/types";

const TERMINAL = ["succeeded", "partial", "failed", "cancelled"];

function describe(e: ProgressEvent): string {
  const d = e.data as Record<string, string | number | null | string[]>;
  switch (e.type) {
    case "plan": return "Plan written and checked";
    case "routing": return `Strategy chosen: ${d.arm} (${d.mode} routing)`;
    case "subtask_started": return `${agentLabel(String(d.agent))} started ${d.subtask}${Number(d.attempt) > 1 ? ` (attempt ${d.attempt})` : ""}: ${d.description}`;
    case "tool_call": return `${agentLabel(String(d.agent))} called ${d.tool}${d.note ? ` (${d.note})` : ""}`;
    case "tool_result": return `${d.tool} ${d.ok ? `returned evidence ${d.evidence_id ?? ""}` : `failed: ${d.error}`} in ${fmtMs(Number(d.latency_ms))}`;
    case "critic": return `Critic ${d.decision === "approve" ? "accepted" : d.decision === "revise" ? "sent back" : String(d.decision)} ${d.subtask}${(d.failed_checks as string[])?.length ? `; failed checks: ${(d.failed_checks as string[]).join(", ")}` : ""}`;
    case "approval_requested": return `Waiting for your approval: ${d.justification}`;
    case "completed": return `Finished: ${d.outcome}`;
    case "error": return `Error in ${d.node}: ${d.code}`;
    case "status": return `Status: ${d.status}`;
    default: return e.type.replaceAll("_", " ");
  }
}

function useLiveEvents(id: string, enabled: boolean, onDone: () => void) {
  const [events, setEvents] = useState<ProgressEvent[]>([]);
  useEffect(() => {
    if (!enabled) return;
    const ctrl = new AbortController();
    setEvents([]);
    streamEvents(`/tasks/${id}/events`, (ev) => {
      if (ev.event === "ping") return;
      const parsed = JSON.parse(ev.data) as Omit<ProgressEvent, "id">;
      setEvents((xs) => [...xs, { ...parsed, id: ev.id }]);
      if (["completed", "critic", "status", "approval_requested"].includes(ev.event)) onDone();
    }, ctrl.signal);
    return () => ctrl.abort();
  }, [id, enabled]); // eslint-disable-line react-hooks/exhaustive-deps
  return events;
}

export default function TaskDetail() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const loc = useLocation();
  const warnings = (loc.state as { warnings?: string[] } | null)?.warnings ?? [];
  const task = useQuery({ queryKey: ["task", id], queryFn: () => api<Detail>(`/tasks/${id}`) });
  const done = task.data ? TERMINAL.includes(task.data.status) : false;
  const trace = useQuery({ queryKey: ["trace", id], queryFn: () => api<Trace>(`/tasks/${id}/trace`), refetchInterval: done ? false : 4000 });
  const refreshAll = () => { qc.invalidateQueries({ queryKey: ["task", id] }); qc.invalidateQueries({ queryKey: ["trace", id] }); };
  const events = useLiveEvents(id, !!task.data, refreshAll);
  const hasReport = !!task.data?.final_result?.report_id;
  const report = useQuery({ queryKey: ["report", id], enabled: hasReport,
    queryFn: () => api<string>(`/tasks/${id}/report?format=html`) });
  const cancel = useMutation({ mutationFn: () => api(`/tasks/${id}/cancel`, { method: "POST" }), onSuccess: refreshAll });
  const [rating, setRating] = useState(0);
  const feedback = useMutation({ mutationFn: (r: number) => api(`/tasks/${id}/feedback`, { method: "POST", body: JSON.stringify({ rating: r }) }) });

  if (task.error) return <ErrorNote error={task.error} />;
  const t = task.data;
  if (!t) return <Loading what="Loading task" />;
  const tr = trace.data;
  const tokens = (tr?.llm_calls ?? []).reduce((a, c) => a + c.tokens_in + c.tokens_out, 0);
  const duration = t.started_at && t.completed_at ? new Date(t.completed_at).getTime() - new Date(t.started_at).getTime() : null;
  const arm = t.final_result?.arm;
  const violations = t.final_result?.violations ?? [];

  return (
    <div>
      <Link to="/tasks" className="text-sm text-graphite hover:text-ink underline-offset-4 hover:underline">All tasks</Link>
      <h1 className="mt-2 text-[1.6rem] leading-snug font-[650] tracking-[-0.015em] max-w-[60ch]">{t.objective}</h1>

      <div className="mt-5 pb-6 flex flex-wrap items-start gap-x-10 gap-y-4">
        <div>
          <div className="text-[13px] text-graphite">Status</div>
          <Status value={t.status} />
        </div>
        <Facts items={[
          ["Category", humanize(t.task_category)],
          ["Strategy", arm ? <span title={ARM_LABEL[arm]}>{arm.charAt(0).toUpperCase() + arm.slice(1)}</span> : "–"],
          ["Tokens", fmtNum(tokens)],
          ["Cost", fmtUsd(t.est_cost_usd)],
          ["Duration", fmtMs(duration)],
          ["Submitted", fmtTime(t.created_at)],
        ]} />
        {!done && (
          <Button variant="quiet" className="ml-auto" disabled={cancel.isPending || t.status === "cancelling"}
            onClick={() => cancel.mutate()}>{t.status === "cancelling" ? "Cancelling…" : "Cancel task"}</Button>
        )}
      </div>

      <div className="space-y-2 mb-6 empty:hidden">
        {warnings.map((w) => <Notice key={w}>{w}</Notice>)}
        {t.status === "awaiting_approval" && (
          <Notice>An agent wants to do something that needs your permission. <Link className="underline underline-offset-2 font-medium" to="/approvals">Review it on Approvals</Link>.</Notice>
        )}
        {t.error && <ErrorNote error={`${t.error.code}: ${t.error.message}`} />}
      </div>

      <Section title="Run" aside={tr ? `${tr.agent_runs.length} agent runs, ${tr.tool_calls.length} tool calls` : undefined}>
        {tr ? <RunTimeline trace={tr} live={!done} /> : <Loading what="Loading trace" />}
      </Section>

      <div className="grid gap-x-12 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <Section title="Plan" aside={t.subtasks.length ? `${t.subtasks.filter((s) => s.status === "succeeded").length} of ${t.subtasks.length} done` : undefined}>
          {t.subtasks.length ? (
            <ol className="divide-y divide-rule-soft">
              {t.subtasks.map((s) => (
                <li key={s.key} className="py-3 grid grid-cols-[2.5rem_minmax(0,1fr)_auto] gap-x-3">
                  <span className="text-graphite tnum text-sm pt-0.5">{s.key}</span>
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 text-sm text-graphite">
                      <span className="size-2.5 rounded-[2px]" style={{ background: agentColor(s.agent) }} />
                      {[agentLabel(s.agent), s.attempts > 1 && `${s.attempts} attempts`, s.optional && "optional"].filter(Boolean).join(", ")}
                    </div>
                    <p className="mt-0.5">{s.description}</p>
                    {s.depends_on.length > 0 && <p className="text-[13px] text-mist mt-0.5">Needs {s.depends_on.join(", ")}</p>}
                  </div>
                  <Status value={s.status} />
                </li>
              ))}
            </ol>
          ) : <p className="text-sm text-graphite">{done ? "No plan was produced." : "The supervisor is writing the plan…"}</p>}
        </Section>

        <Section title="Activity" aside={!done ? <span className="inline-flex items-center gap-1.5"><span className="size-2 rounded-full bg-busy breathe" />Live</span> : undefined}>
          <ol className="text-sm max-h-[26rem] overflow-y-auto pr-2 space-y-2" aria-live="polite">
            {events.map((e, i) => (
              <li key={e.id ?? i} className="grid grid-cols-[4.25rem_minmax(0,1fr)] gap-2">
                <time className="text-mist tnum text-[13px] pt-px">{new Date(e.ts).toLocaleTimeString([], { hourCycle: "h23", hour: "2-digit", minute: "2-digit", second: "2-digit" })}</time>
                <span className={e.type === "error" ? "text-bad" : e.type === "approval_requested" ? "text-[#7a5210] font-medium" : ""}>{describe(e)}</span>
              </li>
            ))}
            {!events.length && <li className="text-graphite">{done ? "This task has finished. The run above shows what happened." : "Waiting for the first update…"}</li>}
          </ol>
        </Section>
      </div>

      {hasReport && (
        <Section title="Report" aside={
          <span className="flex gap-2">
            <Button variant="quiet" onClick={() => download(`/tasks/${id}/report?format=md`, `report-${id}.md`)}>Download Markdown</Button>
            <Button variant="quiet" onClick={() => download(`/tasks/${id}/report?format=pdf`, `report-${id}.pdf`)}>Download PDF</Button>
          </span>}>
          {violations.length > 0 && (
            <div className="mb-4"><Notice>{violations.length === 1 ? "One figure" : `${violations.length} figures`} could not be matched to recorded evidence and {violations.length === 1 ? "was" : "were"} replaced with [unverified].</Notice></div>
          )}
          <div className="max-w-[860px] bg-sheet rounded-md border border-rule px-6 py-8 sm:px-12 sm:py-10 shadow-[0_1px_0_#cbd1c9,0_12px_32px_-20px_rgba(22,38,43,0.35)]">
            {/* HTML is generated server-side from escaped markdown with unsafe links neutralised. */}
            <article className="report" dangerouslySetInnerHTML={{ __html: report.data ?? "" }} />
          </div>
          <div className="mt-5 flex flex-wrap items-center gap-3 text-sm">
            <span id="rate-label">How useful was this report?</span>
            <div role="radiogroup" aria-labelledby="rate-label" className="flex gap-1">
              {[1, 2, 3, 4, 5].map((n) => (
                <button key={n} role="radio" aria-checked={rating === n} aria-label={`${n} of 5`}
                  className={`size-9 rounded-md border tnum ${rating >= n ? "bg-ink text-sheet border-ink" : "border-rule hover:border-graphite"}`}
                  onClick={() => { setRating(n); feedback.mutate(n); }}>{n}</button>))}
            </div>
            {feedback.isSuccess && <span className="text-good">Rating saved. It counts towards how strategies are chosen.</span>}
            <ErrorNote error={feedback.error} />
          </div>
        </Section>
      )}

      <Section title="Records" aside="Everything the run logged, for audit">
        <div className="space-y-2">
          <Records title="Evidence" count={tr?.evidence.length}>
            <Table head={["ID", "Kind", "Source", "Trust"]}
              rows={(tr?.evidence ?? []).map((e) => [<span key="i" className="tnum">{e.id}</span>, humanize(e.kind),
                <span key="s" className="break-all">{e.source_ref}</span>, e.untrusted ? "External, treated as untrusted" : "Internal"])}
              empty="No evidence recorded." />
          </Records>
          <Records title="Agent runs" count={tr?.agent_runs.length}>
            <Table head={["Agent", "Subtask", { label: "Attempt", num: true }, "Status", "Summary", { label: "Started", num: true }]}
              rows={(tr?.agent_runs ?? []).map((r) => [agentLabel(r.agent), r.subtask ?? "–", r.attempt, <Status key="s" value={r.status} />,
                <span key="m" className="text-graphite">{r.summary ?? ""}</span>, fmtTime(r.started_at)])} />
          </Records>
          <Records title="Tool calls" count={tr?.tool_calls.length}>
            <Table head={["Server", "Tool", "Status", { label: "Latency", num: true }]}
              rows={(tr?.tool_calls ?? []).map((c) => [c.server, c.tool,
                <span key="s" className="inline-flex gap-2"><Status value={c.status} />{c.error_code && <span className="text-graphite">{c.error_code}</span>}</span>, fmtMs(c.latency_ms)])} />
          </Records>
          <Records title="Model calls" count={tr?.llm_calls.length}>
            <Table head={["Model", { label: "Tokens in", num: true }, { label: "Tokens out", num: true }, { label: "Cost", num: true }, { label: "Latency", num: true }, "Fallback"]}
              rows={(tr?.llm_calls ?? []).map((c) => [c.model, fmtNum(c.tokens_in), fmtNum(c.tokens_out), fmtUsd(c.cost_usd), fmtMs(c.latency_ms), c.fallback_used ? "Yes" : "No"])} />
            <p className="mt-2 text-[13px] text-graphite">Model reasoning is never stored or shown. Only plans, events and tool calls are kept.</p>
          </Records>
          <Records title="Guardrail events" count={tr?.guardrail_events.length}>
            <Table head={["Layer", "Rule", "Action", { label: "When", num: true }]}
              rows={(tr?.guardrail_events ?? []).map((g) => [humanize(g.layer), humanize(g.rule), <Status key="a" value={g.action} />, fmtTime(g.created_at)])}
              empty="No guardrail was triggered." />
          </Records>
        </div>
      </Section>
    </div>
  );
}

function Records({ title, count, children }: { title: string; count?: number; children: React.ReactNode }) {
  return (
    <details className="group border border-rule rounded-md bg-sheet/50 open:bg-sheet">
      <summary className="cursor-pointer select-none list-none flex items-center gap-2 px-4 h-11 font-medium">
        <span aria-hidden className="text-graphite transition-transform group-open:rotate-90">▸</span>
        {title}
        <span className="text-graphite font-normal tnum">{count ?? "…"}</span>
      </summary>
      <div className="px-4 pb-4">{children}</div>
    </details>
  );
}
