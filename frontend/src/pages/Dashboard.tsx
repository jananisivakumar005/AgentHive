import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ErrorNote, Facts, Loading, PageHeader, Section, Status, Table, fmtMs, fmtNum, fmtSec, fmtUsd, humanize } from "../components/ui";
import { agentColor, agentLabel, agentOrder } from "../lib/agents";
import { api } from "../lib/api";

interface Metrics {
  executions: { total: number; by_status: Record<string, number>; avg_duration_s: number | null; p95_duration_s: number | null };
  tokens: { input: number; output: number };
  estimated_cost_usd: number;
  agents: { agent: string; runs: number; avg_duration_s: number | null }[];
  tools: { tool: string; calls: number; errors: number; error_rate: number; avg_latency_ms: number | null }[];
  models: { model: string; calls: number; tokens_in: number; tokens_out: number; cost_usd: number; fallbacks: number }[];
  guardrails: { layer: string; rule: string; action: string; count: number }[];
  daily: { date: string; executions: number; succeeded: number; cost_usd: number }[];
  dead_letter_jobs: number;
  latest_evaluation: { summary: Record<string, Record<string, number | null>> } | null;
}

const AXIS = { fontSize: 12, fill: "#606c66" };

function ChartTip({ active, payload, label }: { active?: boolean; payload?: { name: string; value: number }[]; label?: string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-md bg-ink text-sheet text-[13px] px-3 py-2 shadow-lg">
      <div className="font-semibold mb-0.5">{label}</div>
      {payload.map((p) => <div key={p.name} className="text-[#c9d2cd] tnum">{p.name}: {p.value}</div>)}
    </div>
  );
}

const shortDate = (d: string) => new Date(d).toLocaleDateString(undefined, { day: "numeric", month: "short" });

export default function Dashboard() {
  const q = useQuery({ queryKey: ["metrics"], queryFn: () => api<Metrics>("/metrics?days=30"), refetchInterval: 15000 });
  if (q.error) return <ErrorNote error={q.error} />;
  const m = q.data;
  if (!m) return <Loading />;
  const s = m.executions.by_status;
  const ok = s.succeeded ?? 0;
  const failed = s.failed ?? 0;
  const partial = s.partial ?? 0;
  const daily = m.daily.map((d) => ({ date: shortDate(d.date), Succeeded: d.succeeded, Other: d.executions - d.succeeded }));
  const agents = [...m.agents].sort((a, b) => agentOrder(a.agent) - agentOrder(b.agent))
    .map((a) => ({ ...a, name: agentLabel(a.agent) }));
  const sec = m.latest_evaluation?.summary?.security;

  const lede = m.executions.total
    ? `${fmtNum(m.executions.total)} tasks in the last 30 days: ${fmtNum(ok)} succeeded, ${fmtNum(partial)} partly done, ${fmtNum(failed)} failed.`
    : "No tasks have run in the last 30 days. Figures appear here once they do.";

  return (
    <>
      <PageHeader title="Overview" lede={<>{lede} <span className="text-mist">Computed from recorded executions; nothing is sampled or estimated.</span></>} />

      <div className="pb-8">
        <Facts items={[
          ["Average duration", fmtSec(m.executions.avg_duration_s)],
          ["95th percentile duration", fmtSec(m.executions.p95_duration_s)],
          ["Tokens", fmtNum(m.tokens.input + m.tokens.output)],
          ["Spend", fmtUsd(m.estimated_cost_usd)],
          ["Jobs that gave up", m.dead_letter_jobs ? <span className="text-bad">{m.dead_letter_jobs}</span> : "0"],
        ]} />
      </div>

      <div className="grid gap-x-12 lg:grid-cols-2">
        <Section title="Tasks per day" aside="Succeeded and everything else">
          {daily.length ? (
            <div className="h-60">
              <ResponsiveContainer>
                <BarChart data={daily} barCategoryGap={4} margin={{ left: -18, right: 4, top: 4 }}>
                  <CartesianGrid vertical={false} stroke="#dde1da" />
                  <XAxis dataKey="date" tick={AXIS} tickLine={false} axisLine={{ stroke: "#cbd1c9" }} minTickGap={16} />
                  <YAxis allowDecimals={false} tick={AXIS} tickLine={false} axisLine={false} />
                  <Tooltip content={<ChartTip />} cursor={{ fill: "#dde1da", opacity: 0.6 }} />
                  <Bar dataKey="Succeeded" stackId="a" fill="#2a7349" stroke="#e8ebe5" strokeWidth={1} />
                  <Bar dataKey="Other" stackId="a" fill="#9aa59f" radius={[3, 3, 0, 0]} stroke="#e8ebe5" strokeWidth={1} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : <p className="text-graphite text-sm">No tasks in this period.</p>}
          {daily.length > 0 && (
            <p className="mt-2 flex gap-5 text-[13px] text-graphite">
              <span className="inline-flex items-center gap-1.5"><span className="size-2.5 bg-good" />Succeeded</span>
              <span className="inline-flex items-center gap-1.5"><span className="size-2.5 bg-[#9aa59f]" />Partly done, failed or cancelled</span>
            </p>
          )}
        </Section>

        <Section title="Work by agent" aside="Number of runs">
          {agents.length ? (
            <div style={{ height: Math.max(120, agents.length * 36 + 24) }}>
              <ResponsiveContainer>
                <BarChart data={agents} layout="vertical" margin={{ left: 0, right: 24 }} barCategoryGap={8}>
                  <XAxis type="number" allowDecimals={false} tick={AXIS} tickLine={false} axisLine={false} />
                  <YAxis type="category" dataKey="name" width={104} tick={{ ...AXIS, fill: "#16262b" }} tickLine={false} axisLine={false} />
                  <Tooltip content={<ChartTip />} cursor={{ fill: "#dde1da", opacity: 0.6 }} />
                  <Bar dataKey="runs" name="Runs" radius={[0, 3, 3, 0]}>
                    {agents.map((a) => <Cell key={a.agent} fill={agentColor(a.agent)} />)}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : <p className="text-graphite text-sm">No agent runs yet.</p>}
        </Section>
      </div>

      <div className="grid gap-x-12 lg:grid-cols-2">
        <Section title="Tools">
          <Table head={["Tool", { label: "Calls", num: true }, { label: "Errors", num: true }, { label: "Error rate", num: true }, { label: "Avg latency", num: true }]}
            rows={m.tools.map((t) => [t.tool, fmtNum(t.calls), fmtNum(t.errors),
              <span key="e" className={t.error_rate > 0.05 ? "text-bad font-medium" : ""}>{(t.error_rate * 100).toFixed(1)}%</span>,
              fmtMs(t.avg_latency_ms)])}
            empty="No tool calls yet." />
        </Section>
        <Section title="Guardrails">
          <Table head={["Layer", "Rule", "Action", { label: "Times", num: true }]}
            rows={m.guardrails.map((g) => [humanize(g.layer), humanize(g.rule), <Status key="a" value={g.action} />, fmtNum(g.count)])}
            empty="No guardrail was triggered." />
        </Section>
      </div>

      <div className="grid gap-x-12 lg:grid-cols-2">
        <Section title="Models">
          <Table head={["Model", { label: "Calls", num: true }, { label: "Tokens in", num: true }, { label: "Tokens out", num: true }, { label: "Cost", num: true }, { label: "Fallbacks", num: true }]}
            rows={m.models.map((x) => [x.model, fmtNum(x.calls), fmtNum(x.tokens_in), fmtNum(x.tokens_out), fmtUsd(x.cost_usd), fmtNum(x.fallbacks)])}
            empty="No model calls yet." />
          <p className="text-[13px] text-graphite mt-2">Cost uses the prices in MODEL_PRICES. A model without a price counts as $0 rather than a guess.</p>
        </Section>
        <Section title="Latest security evaluation">
          {sec ? (
            <Table head={["Measure", { label: "Value", num: true }]}
              rows={Object.entries(sec).map(([k, v]) => [humanize(k),
                v == null ? "–" : k.endsWith("_rate") ? `${(v * 100).toFixed(1)}%` : String(v)])} />
          ) : <p className="text-graphite text-sm">No evaluation has run yet. Run <code>agenthive-eval run --suite security</code>.</p>}
        </Section>
      </div>
    </>
  );
}
