import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ErrorNote, Loading, PageHeader, Status, Table, fmtNum, fmtTime, fmtUsd, humanize, statusLabel } from "../components/ui";
import { api } from "../lib/api";
import type { TaskSummary } from "../lib/types";

const FILTERS = ["all", "running", "awaiting_approval", "succeeded", "partial", "failed"] as const;
const LIVE = ["queued", "running", "cancelling"];

export default function Tasks() {
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("all");
  const q = useQuery({
    queryKey: ["tasks"],
    queryFn: () => api<{ items: TaskSummary[] }>("/tasks?limit=50"),
    refetchInterval: 5000,
  });
  const items = q.data?.items ?? [];
  const live = items.filter((t) => LIVE.includes(t.status)).length;
  const waiting = items.filter((t) => t.status === "awaiting_approval").length;
  const shown = items.filter((t) => filter === "all" || (filter === "running" ? LIVE.includes(t.status) : t.status === filter));

  const lede = !items.length ? "Every task you submit is listed here with its status and cost."
    : [live && `${live} in progress`, waiting && `${waiting} waiting for your approval`].filter(Boolean).join(", ")
      || `${items.length} recent ${items.length === 1 ? "task" : "tasks"}, none in progress.`;

  return (
    <>
      <PageHeader title="Tasks" lede={lede}
        actions={<Link to="/tasks/new" className="inline-flex items-center h-9 px-3.5 rounded-md bg-ink text-sheet text-sm font-medium hover:bg-[#24393f]">New task</Link>} />
      <ErrorNote error={q.error} />
      {q.isLoading ? <Loading /> : (
        <>
          {items.length > 0 && (
            <div role="group" aria-label="Filter by status" className="flex flex-wrap gap-1.5 mb-4">
              {FILTERS.map((f) => (
                <button key={f} onClick={() => setFilter(f)} aria-pressed={filter === f}
                  className={`h-8 px-3 rounded-md text-sm border ${filter === f ? "bg-ink text-sheet border-ink" : "border-rule text-graphite hover:text-ink hover:border-mist"}`}>
                  {f === "all" ? "All" : f === "running" ? "In progress" : statusLabel(f)}
                </button>
              ))}
            </div>
          )}
          {/* Narrow screens get a stacked list; the table needs room for its columns. */}
          <ul className="md:hidden divide-y divide-rule-soft border-t-[1.5px] border-ink">
            {shown.map((t) => (
              <li key={t.id} className="py-3">
                <Link to={`/tasks/${t.id}`} className="font-medium line-clamp-3">{t.objective}</Link>
                <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-graphite">
                  <Status value={t.status} />
                  <span>{fmtUsd(t.est_cost_usd)}</span>
                  <span>{fmtTime(t.created_at)}</span>
                </div>
              </li>
            ))}
            {!shown.length && <li className="py-3 text-sm text-graphite">{items.length ? "No tasks match this filter." : "No tasks yet."}</li>}
          </ul>
          <div className="hidden md:block">
          <Table
            head={["Objective", "Status", "Category", { label: "Tokens", num: true }, { label: "Cost", num: true }, { label: "Submitted", num: true }]}
            rows={shown.map((t) => [
              <Link key={t.id} to={`/tasks/${t.id}`} className="font-medium line-clamp-2 max-w-[60ch] hover:underline underline-offset-4">{t.objective}</Link>,
              <Status key="s" value={t.status} />,
              <span key="c" className="text-graphite">{humanize(t.task_category)}</span>,
              fmtNum(t.tokens_in + t.tokens_out),
              fmtUsd(t.est_cost_usd),
              <span key="d" className="text-graphite">{fmtTime(t.created_at)}</span>,
            ])}
            empty={items.length
              ? "No tasks match this filter."
              : <>No tasks yet. <Link to="/tasks/new" className="underline underline-offset-4 text-ink">Describe a business question</Link> and the agents will plan and run it.</>}
          />
          </div>
        </>
      )}
    </>
  );
}
