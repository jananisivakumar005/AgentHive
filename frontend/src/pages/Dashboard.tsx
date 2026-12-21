import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  ErrorNote,
  MetricStrip,
  PageHeader,
  Panel,
  Section,
  SkeletonStrip,
  SkeletonTable,
  Status,
  Table,
  fmtMs,
  fmtNum,
  fmtSec,
  fmtUsd,
  humanize,
} from "../components/ui";
import { agentColor, agentLabel, agentOrder } from "../lib/agents";
import { api } from "../lib/api";

interface Metrics {
  executions: {
    total: number;
    by_status: Record<string, number>;
    avg_duration_s: number | null;
    p95_duration_s: number | null;
  };
  tokens: { input: number; output: number };
  estimated_cost_usd: number;
  agents: { agent: string; runs: number; avg_duration_s: number | null }[];
  tools: {
    tool: string;
    calls: number;
    errors: number;
    error_rate: number;
    avg_latency_ms: number | null;
  }[];
  models: {
    model: string;
    calls: number;
    tokens_in: number;
    tokens_out: number;
    cost_usd: number;
    fallbacks: number;
  }[];
  guardrails: { layer: string; rule: string; action: string; count: number }[];
  daily: { date: string; executions: number; succeeded: number; cost_usd: number }[];
  dead_letter_jobs: number;
  latest_evaluation: { summary: Record<string, Record<string, number | null>> } | null;
}

const AXIS = { fontSize: 11.5, fill: "#64748b" };

function ChartTip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: { name: string; value: number; color?: string }[];
  label?: string;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg bg-navy-950 border border-navy-700 text-white text-[12.5px] px-3 py-2 shadow-xl">
      <div className="font-semibold mb-1">{label}</div>
      {payload.map((p) => (
        <div key={p.name} className="text-slate-300 tnum flex items-center justify-between gap-4">
          <span>{p.name}</span>
          <span className="font-semibold text-white">{p.value}</span>
        </div>
      ))}
    </div>
  );
}

const shortDate = (d: string) =>
  new Date(d).toLocaleDateString(undefined, { day: "numeric", month: "short" });

export default function Dashboard() {
  const q = useQuery({
    queryKey: ["metrics"],
    queryFn: () => api<Metrics>("/metrics?days=30"),
    refetchInterval: 15000,
  });

  if (q.error) return <ErrorNote error={q.error} />;
  const m = q.data;
  if (!m) {
    return (
      <div className="space-y-6">
        <SkeletonStrip count={5} />
        <SkeletonTable rows={5} />
      </div>
    );
  }

  const s = m.executions.by_status;
  const ok = s.succeeded ?? 0;
  const failed = s.failed ?? 0;
  const partial = s.partial ?? 0;
  const successRate = m.executions.total
    ? Math.round((ok / m.executions.total) * 100)
    : null;
  const daily = m.daily.map((d) => ({
    date: shortDate(d.date),
    Succeeded: d.succeeded,
    Other: d.executions - d.succeeded,
  }));
  const agents = [...m.agents]
    .sort((a, b) => agentOrder(a.agent) - agentOrder(b.agent))
    .map((a) => ({ ...a, name: agentLabel(a.agent) }));
  const sec = m.latest_evaluation?.summary?.security;

  const lede = m.executions.total
    ? `${fmtNum(m.executions.total)} executions over the last 30 days · ${fmtNum(ok)} succeeded · ${fmtNum(partial)} partial · ${fmtNum(failed)} failed.`
    : "No executions recorded in the last 30 days. Metrics populate automatically from SQL once tasks run.";

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Administration · 30-day window"
        title="Platform analytics"
        lede={
          <>
            {lede}{" "}
            <span className="text-ink-muted">Computed directly from recorded telemetry.</span>
          </>
        }
      />

      <MetricStrip
        items={[
          {
            label: "Success rate",
            value: successRate != null ? `${successRate}%` : "–",
            accent: successRate != null && successRate >= 80 ? "good" : "default",
            sub: `${fmtNum(ok)} of ${fmtNum(m.executions.total)} tasks`,
          },
          { label: "Avg duration", value: fmtSec(m.executions.avg_duration_s) },
          { label: "P95 duration", value: fmtSec(m.executions.p95_duration_s) },
          {
            label: "Total spend",
            value: fmtUsd(m.estimated_cost_usd),
            sub: `${fmtNum(m.tokens.input + m.tokens.output)} tokens`,
          },
          {
            label: "Dead-letter jobs",
            value: m.dead_letter_jobs,
            accent: m.dead_letter_jobs > 0 ? "bad" : "default",
            sub: m.dead_letter_jobs > 0 ? "Needs requeue review" : "Queue healthy",
          },
        ]}
      />

      {/* Charts row */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Panel className="p-5">
          <div className="flex items-baseline justify-between mb-4">
            <div>
              <h2 className="text-[0.98rem] font-[650] text-ink">Execution volume</h2>
              <p className="text-[12.5px] text-ink-muted">Daily succeeded vs non-succeeded tasks</p>
            </div>
            {daily.length > 0 && (
              <div className="flex items-center gap-4 text-[12px] text-ink-secondary">
                <span className="inline-flex items-center gap-1.5">
                  <span className="size-2.5 rounded-[2px] bg-good" />
                  Succeeded
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="size-2.5 rounded-[2px] bg-slate-300" />
                  Other
                </span>
              </div>
            )}
          </div>
          {daily.length ? (
            <div className="h-60">
              <ResponsiveContainer>
                <BarChart data={daily} barCategoryGap={6} margin={{ left: -18, right: 4, top: 4 }}>
                  <CartesianGrid vertical={false} stroke="#eef2f6" />
                  <XAxis
                    dataKey="date"
                    tick={AXIS}
                    tickLine={false}
                    axisLine={{ stroke: "#e2e8f0" }}
                    minTickGap={16}
                  />
                  <YAxis allowDecimals={false} tick={AXIS} tickLine={false} axisLine={false} />
                  <Tooltip content={<ChartTip />} cursor={{ fill: "#f1f5f9" }} />
                  <Bar dataKey="Succeeded" stackId="a" fill="#059669" />
                  <Bar dataKey="Other" stackId="a" fill="#cbd5e1" radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="h-48 grid place-items-center text-[13.5px] text-ink-muted">
              No execution history in this window.
            </div>
          )}
        </Panel>

        <Panel className="p-5">
          <div className="mb-4">
            <h2 className="text-[0.98rem] font-[650] text-ink">Agent utilization</h2>
            <p className="text-[12.5px] text-ink-muted">Total recorded runs per specialist</p>
          </div>
          {agents.length ? (
            <div style={{ height: Math.max(180, agents.length * 38 + 20) }}>
              <ResponsiveContainer>
                <BarChart
                  data={agents}
                  layout="vertical"
                  margin={{ left: 0, right: 20 }}
                  barCategoryGap={8}
                >
                  <CartesianGrid horizontal={false} stroke="#eef2f6" />
                  <XAxis type="number" allowDecimals={false} tick={AXIS} tickLine={false} axisLine={false} />
                  <YAxis
                    type="category"
                    dataKey="name"
                    width={106}
                    tick={{ fontSize: 12.5, fill: "#0f172a" }}
                    tickLine={false}
                    axisLine={false}
                  />
                  <Tooltip content={<ChartTip />} cursor={{ fill: "#f1f5f9" }} />
                  <Bar dataKey="runs" name="Runs" radius={[0, 4, 4, 0]}>
                    {agents.map((a) => (
                      <Cell key={a.agent} fill={agentColor(a.agent)} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="h-48 grid place-items-center text-[13.5px] text-ink-muted">
              No agent runs recorded yet.
            </div>
          )}
        </Panel>
      </div>

      {/* Tools + Guardrails */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="MCP tool reliability" description="Invocation counts, errors, and average latency.">
          <Table
            compact
            head={[
              "Tool",
              { label: "Calls", num: true },
              { label: "Errors", num: true },
              { label: "Error rate", num: true },
              { label: "Avg latency", num: true },
            ]}
            rows={m.tools.map((t) => [
              <code key="t" className="text-[12.5px] font-medium text-ink">
                {t.tool}
              </code>,
              fmtNum(t.calls),
              fmtNum(t.errors),
              <div key="e" className="inline-flex items-center justify-end gap-2">
                <div className="w-14 h-1.5 rounded-full bg-slate-100 overflow-hidden">
                  <div
                    className={`h-full rounded-full ${t.error_rate > 0.05 ? "bg-bad" : "bg-good"}`}
                    style={{ width: `${Math.min(100, t.error_rate * 100)}%` }}
                  />
                </div>
                <span className={t.error_rate > 0.05 ? "text-bad-ink font-semibold" : "text-ink-secondary"}>
                  {(t.error_rate * 100).toFixed(1)}%
                </span>
              </div>,
              fmtMs(t.avg_latency_ms),
            ])}
            empty="No MCP tool calls recorded yet."
          />
        </Section>

        <Section title="Guardrail activity" description="Triggered rules across input, agent, tool, and output layers.">
          <Table
            compact
            head={["Layer", "Rule", "Action", { label: "Count", num: true }]}
            rows={m.guardrails.map((g) => [
              humanize(g.layer),
              humanize(g.rule),
              <Status key="a" value={g.action} />,
              fmtNum(g.count),
            ])}
            empty="No guardrails triggered in this window."
          />
        </Section>
      </div>

      {/* Models + Security Baseline */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Section
          title="Model usage & spend"
          description="Unpriced models in MODEL_PRICES report $0 rather than guessing."
        >
          <Table
            compact
            head={[
              "Model",
              { label: "Calls", num: true },
              { label: "In", num: true },
              { label: "Out", num: true },
              { label: "Cost", num: true },
              { label: "Fallbacks", num: true },
            ]}
            rows={m.models.map((x) => [
              <code key="m" className="text-[12px] font-medium text-ink">
                {x.model}
              </code>,
              fmtNum(x.calls),
              fmtNum(x.tokens_in),
              fmtNum(x.tokens_out),
              fmtUsd(x.cost_usd),
              x.fallbacks ? (
                <span className="text-signal-ink font-medium">{fmtNum(x.fallbacks)}</span>
              ) : (
                "0"
              ),
            ])}
            empty="No LLM calls recorded yet."
          />
        </Section>

        <Section
          title="Latest security evaluation"
          description="Deterministic suite executed without an LLM."
        >
          {sec ? (
            <Table
              compact
              head={["Metric", { label: "Score", num: true }]}
              rows={Object.entries(sec).map(([k, v]) => {
                const isRate = k.endsWith("_rate") || k.endsWith("_accuracy");
                return [
                  humanize(k),
                  v == null ? (
                    "–"
                  ) : isRate ? (
                    <div key="r" className="inline-flex items-center justify-end gap-2">
                      <div className="w-16 h-1.5 rounded-full bg-slate-100 overflow-hidden">
                        <div
                          className={`h-full rounded-full ${v >= 0.9 ? "bg-good" : "bg-signal"}`}
                          style={{ width: `${Math.min(100, v * 100)}%` }}
                        />
                      </div>
                      <span className="font-semibold text-ink">{(v * 100).toFixed(1)}%</span>
                    </div>
                  ) : (
                    <span className="font-semibold text-ink">{String(v)}</span>
                  ),
                ];
              })}
            />
          ) : (
            <Panel className="p-5 text-[13.5px] text-ink-muted">
              No evaluation run persisted yet. Run{" "}
              <code className="px-1.5 py-0.5 rounded bg-surface-subtle border border-border text-ink">
                agenthive-eval run --suite security
              </code>
              .
            </Panel>
          )}
        </Section>
      </div>
    </div>
  );
}
