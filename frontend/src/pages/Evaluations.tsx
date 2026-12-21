import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { IconFlask } from "../components/Icons";
import {
  Empty,
  ErrorNote,
  MetricStrip,
  PageHeader,
  Panel,
  Section,
  SkeletonTable,
  Status,
  Table,
  fmtTime,
} from "../components/ui";
import { api } from "../lib/api";

interface Run {
  id: string;
  created_at: string;
  mode: string;
  dataset_version: string;
  git_sha: string | null;
  summary: Record<string, unknown>;
}
interface RunDetail {
  results: { case_id: string; passed: boolean; metrics: Record<string, unknown> }[];
}
type Summary = {
  security?: { passed: number; cases: number };
  agents?: { task_completion_rate?: number; mean_score?: number; ran?: number };
};

const MODE_LABEL: Record<string, string> = {
  live: "Live models",
  record: "Live, recorded",
  replay: "Replay cassettes",
  deterministic: "Deterministic",
};

const pct = (v: number | undefined) => (v == null ? "–" : `${(v * 100).toFixed(0)}%`);

function MetricList({ metrics }: { metrics: Record<string, unknown> }) {
  const entries = Object.entries(metrics);
  if (!entries.length) return <span className="text-ink-muted">–</span>;
  return (
    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-[12.5px]">
      {entries.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-ink-muted">{k.replaceAll("_", " ")}</dt>
          <dd className="break-words tnum font-medium text-ink">
            {typeof v === "object" ? JSON.stringify(v) : String(v)}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export default function Evaluations() {
  const runs = useQuery({ queryKey: ["evals"], queryFn: () => api<Run[]>("/evaluations") });
  const [sel, setSel] = useState<string | null>(null);
  const [failedOnly, setFailedOnly] = useState(false);
  const detail = useQuery({
    queryKey: ["eval", sel],
    enabled: !!sel,
    queryFn: () => api<RunDetail>(`/evaluations/${sel}`),
  });

  const list = runs.data ?? [];
  const latestSec = (list[0]?.summary as Summary | undefined)?.security;
  const latestAgents = (list[0]?.summary as Summary | undefined)?.agents;
  const results = (detail.data?.results ?? []).filter((r) => !failedOnly || !r.passed);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Administration · Quality"
        title="Evaluations"
        lede="Benchmark suites verify security guardrails deterministically and compare end-to-end agent runs against computed ground truth."
      />

      <ErrorNote error={runs.error} />

      <MetricStrip
        items={[
          { label: "Recorded runs", value: list.length },
          {
            label: "Latest security",
            value: latestSec ? `${latestSec.passed}/${latestSec.cases}` : "–",
            accent:
              latestSec && latestSec.passed / Math.max(latestSec.cases, 1) >= 0.9
                ? "good"
                : "default",
            sub: latestSec
              ? `${Math.round((latestSec.passed / Math.max(latestSec.cases, 1)) * 100)}% passing`
              : "No run yet",
          },
          {
            label: "Agent completion",
            value: latestAgents?.ran ? pct(latestAgents.task_completion_rate) : "–",
            sub: latestAgents?.ran ? `${latestAgents.ran} cases ran` : "Pending live run",
          },
          {
            label: "Mean agent score",
            value: latestAgents?.mean_score != null ? latestAgents.mean_score.toFixed(2) : "–",
            sub: "0.00 – 1.00 rubric",
          },
          {
            label: "Dataset version",
            value: list[0]?.dataset_version ?? "v1",
            sub: list[0]?.git_sha ? list[0].git_sha.slice(0, 7) : "HEAD",
          },
        ]}
      />

      <Section
        title="Evaluation runs"
        description="Select any run ID to inspect individual test cases and recorded metrics."
      >
        {runs.isLoading ? (
          <SkeletonTable rows={4} />
        ) : (
          <Table
            head={[
              "Run",
              "Mode",
              "Dataset / Commit",
              { label: "Security pass rate", num: true },
              { label: "Agent completion", num: true },
              { label: "Agent score", num: true },
              { label: "Executed", num: true },
            ]}
            rows={list.map((r) => {
              const s = r.summary as Summary;
              const secRatio = s.security
                ? s.security.passed / Math.max(s.security.cases, 1)
                : null;
              const active = sel === r.id;
              return [
                <button
                  key="b"
                  type="button"
                  aria-pressed={active}
                  onClick={() => setSel(r.id)}
                  className={`tnum font-mono text-[12.5px] px-2 py-0.5 rounded border transition-colors cursor-pointer ${
                    active
                      ? "bg-navy-900 text-white border-navy-900"
                      : "bg-surface-subtle text-accent-hover border-border hover:border-accent"
                  }`}
                >
                  {r.id.slice(0, 8)}
                </button>,
                <span key="md" className="text-ink-secondary">
                  {MODE_LABEL[r.mode] ?? r.mode}
                </span>,
                <span key="d" className="text-ink-secondary">
                  {r.dataset_version}
                  {r.git_sha && (
                    <code className="ml-1.5 text-[11.5px] text-ink-muted">
                      {r.git_sha.slice(0, 7)}
                    </code>
                  )}
                </span>,
                secRatio != null && s.security ? (
                  <div key="sr" className="inline-flex items-center justify-end gap-2">
                    <div className="w-16 h-1.5 rounded-full bg-slate-100 overflow-hidden">
                      <div
                        className={`h-full rounded-full ${secRatio >= 0.9 ? "bg-good" : "bg-signal"}`}
                        style={{ width: `${Math.min(100, secRatio * 100)}%` }}
                      />
                    </div>
                    <span className="font-semibold text-ink">
                      {s.security.passed}/{s.security.cases}
                    </span>
                  </div>
                ) : (
                  "–"
                ),
                s.agents?.ran ? (
                  <span key="ac" className="font-medium text-ink">
                    {pct(s.agents.task_completion_rate)}
                  </span>
                ) : (
                  <span key="n" className="text-ink-muted">
                    Not run
                  </span>
                ),
                s.agents?.mean_score != null ? s.agents.mean_score.toFixed(2) : "–",
                <span key="t" className="text-ink-muted">
                  {fmtTime(r.created_at)}
                </span>,
              ];
            })}
            empty={
              <Empty icon={<IconFlask className="size-5" />} title="No evaluation runs recorded">
                Run <code>agenthive-eval run --suite security</code> for the deterministic suite or{" "}
                <code>--suite agents --mode live</code> with a Gemini API key.
              </Empty>
            }
          />
        )}
      </Section>

      {sel && (
        <Section
          title={
            <span>
              Cases in run <code className="text-[14px] text-accent-hover">{sel.slice(0, 8)}</code>
            </span>
          }
          aside={
            <label className="inline-flex items-center gap-2 text-[13px] text-ink-secondary cursor-pointer">
              <input
                type="checkbox"
                className="accent-[#0d9488] size-4"
                checked={failedOnly}
                onChange={(e) => setFailedOnly(e.target.checked)}
              />
              Show failed cases only
            </label>
          }
        >
          {detail.isLoading ? (
            <SkeletonTable rows={4} />
          ) : (
            <Table
              compact
              head={["Case ID", "Result", "Metrics"]}
              rows={results.map((r) => [
                <code key="c" className="tnum text-[12.5px] font-semibold text-ink whitespace-nowrap">
                  {r.case_id}
                </code>,
                <Status key="p" value={r.passed ? "passed" : "failed"} />,
                <MetricList key="m" metrics={r.metrics} />,
              ])}
              empty={
                <Panel className="p-6 text-center text-[13.5px] text-ink-muted">
                  {failedOnly
                    ? "Every case in this run passed."
                    : "No individual cases were recorded for this run."}
                </Panel>
              }
            />
          )}
        </Section>
      )}
    </div>
  );
}
