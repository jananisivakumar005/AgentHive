import { useQuery } from "@tanstack/react-query";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ErrorNote, Facts, Loading, Notice, PageHeader, Section, Table, fmtNum, fmtTime, humanize } from "../components/ui";
import { ARM_LABEL } from "../lib/agents";
import { api } from "../lib/api";

interface Perf {
  mode: string; explore_epsilon: number;
  decisions: { mode: string; arm: string; count: number; avg_reward: number | null; rewarded: number }[];
  shadow_agreement: { executed: string; policy_would_choose: string; count: number }[];
  policies: { version: string; algorithm: string; active: boolean; created_at: string; ope: Record<string, Record<string, { value: number; ci_low: number; ci_high: number }>> | null }[];
  simulation: {
    true_values: Record<string, number>;
    online?: Record<string, { cumulative_regret: number; baseline_regret: number; curve: { step: number; regret: number; baseline_regret: number }[] }>;
  } | null;
}

/** Policies in the simulation chart: fixed order and hues, plus a neutral baseline. */
const POLICIES = [
  { key: "baseline", label: "Fixed rules (baseline)", color: "#7d8983", dash: "5 4" },
  { key: "epsilon_greedy", label: "Epsilon-greedy", color: "#b4562f" },
  { key: "linucb", label: "LinUCB", color: "#3b4a9e" },
  { key: "lints", label: "Linear Thompson sampling", color: "#0a9a82" },
] as const;

const MODE_TEXT: Record<string, string> = {
  baseline: "Fixed rules choose the strategy. Nothing is learned online.",
  shadow: "Fixed rules choose; the trained policy's choice is logged alongside for comparison.",
  adaptive: "The trained policy chooses the strategy, with a share of tasks explored at random.",
};

const ci = (x: { value: number; ci_low: number; ci_high: number }) => `${x.value.toFixed(3)} (${x.ci_low.toFixed(3)} to ${x.ci_high.toFixed(3)})`;

export default function RoutingPage() {
  const q = useQuery({ queryKey: ["routing"], queryFn: () => api<Perf>("/routing/performance") });
  if (q.error) return <ErrorNote error={q.error} />;
  const p = q.data;
  if (!p) return <Loading />;
  const online = p.simulation?.online;
  const ref = online ? Object.values(online)[0]?.curve ?? [] : [];
  const curve = online ? ref.map((pt, i) => ({
    step: pt.step, baseline: pt.baseline_regret,
    ...Object.fromEntries(Object.entries(online).map(([k, v]) => [k, v.curve[i]?.regret])),
  })) : [];
  const last = curve[curve.length - 1] as Record<string, number> | undefined;

  return (
    <>
      <PageHeader title="Routing"
        lede="For each task, a router picks one of three pre-approved strategies. It can't change which agents or tools run, their permissions, or the spending limits." />

      <div className="pb-8">
        <Facts items={[
          ["Mode", p.mode.charAt(0).toUpperCase() + p.mode.slice(1)],
          ["Exploration rate", `${(p.explore_epsilon * 100).toFixed(0)}% of tasks`],
          ["Logged decisions", fmtNum(p.decisions.reduce((a, d) => a + d.count, 0))],
          ["With a reward", fmtNum(p.decisions.reduce((a, d) => a + d.rewarded, 0))],
        ]} />
        <p className="mt-3 text-graphite max-w-[70ch]">{MODE_TEXT[p.mode] ?? ""}</p>
      </div>

      <Section title="Strategies">
        <Table head={["Strategy", "What it means", { label: "Chosen", num: true }, { label: "Rewarded", num: true }, { label: "Average reward", num: true }]}
          rows={["economy", "balanced", "thorough"].map((arm) => {
            const rows = p.decisions.filter((d) => d.arm === arm);
            const n = rows.reduce((a, d) => a + d.count, 0);
            const rw = rows.reduce((a, d) => a + d.rewarded, 0);
            const avg = rw ? rows.reduce((a, d) => a + (d.avg_reward ?? 0) * d.rewarded, 0) / rw : null;
            return [<span key="a" className="font-medium">{arm.charAt(0).toUpperCase() + arm.slice(1)}</span>,
              <span key="m" className="text-graphite">{humanize(ARM_LABEL[arm]?.split(": ")[1])}</span>, fmtNum(n), fmtNum(rw), avg == null ? "–" : avg.toFixed(3)];
          })} />
        <p className="mt-2 text-[13px] text-graphite">Reward combines task outcome, your rating, cost and duration. Model self-scores are excluded.</p>
      </Section>

      <Section title="Trained policies">
        <Table head={["Version", "Algorithm", "Active", { label: "Estimated value (95% interval)", num: true }, { label: "Baseline estimate", num: true }, { label: "Trained", num: true }]}
          rows={p.policies.map((x) => [x.version, POLICIES.find((k) => k.key === x.algorithm)?.label ?? x.algorithm, x.active ? "Yes" : "No",
            x.ope ? ci(x.ope.policy.dr) : "–", x.ope ? x.ope.baseline.dr.value.toFixed(3) : "–", fmtTime(x.created_at)])}
          empty="No policy has been trained. Training needs at least 50 rewarded decisions logged with exploration switched on (ROUTING_EXPLORE_EPSILON above 0)." />
        <p className="mt-2 text-[13px] text-graphite">Values are doubly robust off-policy estimates from logged decisions, not live A/B results.</p>
      </Section>

      {p.simulation && (
        <Section title="Simulation check">
          <Notice>This is a synthetic environment with known rewards. It shows the learning and estimation code works. It is not evidence about real tasks.</Notice>
          {curve.length > 0 && (
            <figure className="mt-5">
              <figcaption className="text-sm mb-2">Cumulative regret against the best strategy, lower is better</figcaption>
              <div className="h-72">
                <ResponsiveContainer>
                  <LineChart data={curve} margin={{ left: -8, right: 16, top: 8 }}>
                    <CartesianGrid vertical={false} stroke="#dde1da" />
                    <XAxis dataKey="step" tick={{ fontSize: 12, fill: "#606c66" }} tickLine={false} axisLine={{ stroke: "#cbd1c9" }} />
                    <YAxis tick={{ fontSize: 12, fill: "#606c66" }} tickLine={false} axisLine={false} />
                    <Tooltip contentStyle={{ background: "#16262b", border: 0, borderRadius: 6, color: "#f6f7f3", fontSize: 13 }}
                      itemStyle={{ color: "#c9d2cd" }} labelFormatter={(s) => `Step ${s}`}
                      formatter={(v, k) => [Number(v).toFixed(2), POLICIES.find((x) => x.key === k)?.label ?? String(k)]} />
                    {POLICIES.filter((x) => x.key === "baseline" || online?.[x.key]).map((x) => (
                      <Line key={x.key} dataKey={x.key} stroke={x.color} strokeWidth={2} dot={false}
                        strokeDasharray={"dash" in x ? x.dash : undefined} isAnimationActive={false} />
                    ))}
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <ul className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-[13px]">
                {POLICIES.filter((x) => x.key === "baseline" || online?.[x.key]).map((x) => (
                  <li key={x.key} className="inline-flex items-center gap-2">
                    <svg width="22" height="6" aria-hidden><line x1="0" x2="22" y1="3" y2="3" stroke={x.color} strokeWidth="2.5" strokeDasharray={"dash" in x ? x.dash : undefined} /></svg>
                    {x.label}{last?.[x.key] != null && <span className="text-graphite tnum">{Number(last[x.key]).toFixed(1)}</span>}
                  </li>
                ))}
              </ul>
            </figure>
          )}
          <div className="mt-6 max-w-xl">
            <Table head={["Policy", { label: "True average reward", num: true }]}
              rows={Object.entries(p.simulation.true_values).map(([k, v]) => [POLICIES.find((x) => x.key === k)?.label ?? k, v.toFixed(4)])} />
          </div>
        </Section>
      )}
    </>
  );
}
