import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { ErrorNote, Loading, PageHeader, Section, Status, Table, fmtTime } from "../components/ui";
import { api } from "../lib/api";

interface Run { id: string; created_at: string; mode: string; dataset_version: string; git_sha: string | null; summary: Record<string, unknown> }
interface RunDetail { results: { case_id: string; passed: boolean; metrics: Record<string, unknown> }[] }
type Summary = { security?: { passed: number; cases: number }; agents?: { task_completion_rate?: number; mean_score?: number; ran?: number } };

const MODE_LABEL: Record<string, string> = {
  live: "Live models",
  record: "Live, recorded",
  replay: "Replayed recording",
  deterministic: "No model",
};

const pct = (v: number | undefined) => (v == null ? "–" : `${(v * 100).toFixed(0)}%`);

function MetricList({ metrics }: { metrics: Record<string, unknown> }) {
  const entries = Object.entries(metrics);
  if (!entries.length) return <span className="text-mist">–</span>;
  return (
    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-[13px]">
      {entries.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-graphite">{k.replaceAll("_", " ")}</dt>
          <dd className="break-words tnum">{typeof v === "object" ? JSON.stringify(v) : String(v)}</dd>
        </div>
      ))}
    </dl>
  );
}

export default function Evaluations() {
  const runs = useQuery({ queryKey: ["evals"], queryFn: () => api<Run[]>("/evaluations") });
  const [sel, setSel] = useState<string | null>(null);
  const [failedOnly, setFailedOnly] = useState(false);
  const detail = useQuery({ queryKey: ["eval", sel], enabled: !!sel, queryFn: () => api<RunDetail>(`/evaluations/${sel}`) });
  const results = (detail.data?.results ?? []).filter((r) => !failedOnly || !r.passed);

  return (
    <>
      <PageHeader title="Evaluations"
        lede="Each run replays the benchmark: security cases are checked without a model; agent cases run the full pipeline and compare answers with known ground truth." />
      <ErrorNote error={runs.error} />
      <Section title="Runs">
        {runs.isLoading ? <Loading /> : (
          <Table head={["Run", "Mode", "Dataset", { label: "Security", num: true }, { label: "Agent tasks completed", num: true }, { label: "Agent score", num: true }, { label: "When", num: true }]}
            rows={(runs.data ?? []).map((r) => {
              const s = r.summary as Summary;
              return [
                <button key="b" className={`tnum underline underline-offset-4 ${sel === r.id ? "font-semibold" : ""}`} aria-pressed={sel === r.id}
                  onClick={() => setSel(r.id)}>{r.id.slice(0, 8)}</button>,
                MODE_LABEL[r.mode] ?? r.mode,
                <span key="d" className="text-graphite">{r.dataset_version}{r.git_sha ? ` at ${r.git_sha.slice(0, 7)}` : ""}</span>,
                s.security ? `${s.security.passed} of ${s.security.cases}` : "–",
                s.agents?.ran ? pct(s.agents.task_completion_rate) : <span key="n" className="text-mist">Not run</span>,
                s.agents?.mean_score != null ? s.agents.mean_score.toFixed(2) : "–",
                fmtTime(r.created_at),
              ];
            })}
            empty={<>No runs yet. <code>agenthive-eval run --suite security</code> needs no model; <code>--suite agents --mode live</code> uses your Gemini key.</>} />
        )}
      </Section>
      {sel && (
        <Section title={`Cases in run ${sel.slice(0, 8)}`}
          aside={<label className="inline-flex items-center gap-2 cursor-pointer"><input type="checkbox" className="accent-ink" checked={failedOnly} onChange={(e) => setFailedOnly(e.target.checked)} />Only failed cases</label>}>
          {detail.isLoading ? <Loading /> : (
            <Table head={["Case", "Result", "Measurements"]}
              rows={results.map((r) => [<span key="c" className="tnum whitespace-nowrap">{r.case_id}</span>,
                <Status key="p" value={r.passed ? "passed" : "failed"} />, <MetricList key="m" metrics={r.metrics} />])}
              empty={failedOnly ? "Every case in this run passed." : "This run has no recorded cases."} />
          )}
        </Section>
      )}
    </>
  );
}
