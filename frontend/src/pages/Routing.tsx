import { useQuery } from "@tanstack/react-query";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  ErrorNote,
  MetricStrip,
  Notice,
  PageHeader,
  Panel,
  Section,
  SkeletonStrip,
  SkeletonTable,
  Table,
  fmtNum,
  fmtTime,
  humanize,
} from "../components/ui";
import { ARM_LABEL } from "../lib/agents";
import { api } from "../lib/api";

interface Perf {
  mode: string;
  explore_epsilon: number;
  decisions: {
    mode: string;
    arm: string;
    count: number;
    avg_reward: number | null;
    rewarded: number;
  }[];
  shadow_agreement: { executed: string; policy_would_choose: string; count: number }[];
  policies: {
    version: string;
    algorithm: string;
    active: boolean;
    created_at: string;
    ope: Record<string, Record<string, { value: number; ci_low: number; ci_high: number }>> | null;
  }[];
  simulation: {
    true_values: Record<string, number>;
    online?: Record<
      string,
      {
        cumulative_regret: number;
        baseline_regret: number;
        curve: { step: number; regret: number; baseline_regret: number }[];
      }
    >;
  } | null;
}

const POLICIES = [
  { key: "baseline", label: "Fixed rules (baseline)", color: "#64748b", dash: "5 4" },
  { key: "epsilon_greedy", label: "Epsilon-greedy", color: "#c2410c" },
  { key: "linucb", label: "LinUCB", color: "#1e3a8a" },
  { key: "lints", label: "Linear Thompson sampling", color: "#0d9488" },
] as const;

const MODE_TEXT: Record<string, string> = {
  baseline: "Fixed rules choose the execution strategy. Nothing is learned online.",
  shadow:
    "Fixed rules execute while the trained policy's choice is logged alongside for zero-risk comparison.",
  adaptive:
    "The trained policy selects strategies while keeping non-zero exploration so logged propensities stay valid.",
};

const ci = (x: { value: number; ci_low: number; ci_high: number }) =>
  `${x.value.toFixed(3)} [${x.ci_low.toFixed(3)}, ${x.ci_high.toFixed(3)}]`;

export default function RoutingPage() {
  const q = useQuery({ queryKey: ["routing"], queryFn: () => api<Perf>("/routing/performance") });
  if (q.error) return <ErrorNote error={q.error} />;
  const p = q.data;
  if (!p) {
    return (
      <div className="space-y-6">
        <SkeletonStrip count={4} />
        <SkeletonTable rows={4} />
      </div>
    );
  }

  const totalDecisions = p.decisions.reduce((a, d) => a + d.count, 0);
  const totalRewarded = p.decisions.reduce((a, d) => a + d.rewarded, 0);
  const online = p.simulation?.online;
  const ref = online ? (Object.values(online)[0]?.curve ?? []) : [];
  const curve = online
    ? ref.map((pt, i) => ({
        step: pt.step,
        baseline: pt.baseline_regret,
        ...Object.fromEntries(Object.entries(online).map(([k, v]) => [k, v.curve[i]?.regret])),
      }))
    : [];
  const last = curve[curve.length - 1] as Record<string, number> | undefined;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Administration · Adaptive control"
        title="Strategy routing"
        lede="Selects among three pre-approved execution strategies (Economy, Balanced, Thorough). Routing policies can never widen permissions, tools, or hard spending limits."
      />

      <MetricStrip
        items={[
          {
            label: "Active mode",
            value: p.mode.charAt(0).toUpperCase() + p.mode.slice(1),
            accent: p.mode === "adaptive" ? "accent" : "default",
          },
          {
            label: "Exploration ε",
            value: `${(p.explore_epsilon * 100).toFixed(0)}%`,
            sub: "Random arm share",
          },
          { label: "Logged decisions", value: fmtNum(totalDecisions) },
          { label: "With reward", value: fmtNum(totalRewarded) },
          { label: "Policies trained", value: p.policies.length },
        ]}
      />

      <Notice tone="info">{MODE_TEXT[p.mode] ?? ""}</Notice>

      <Section
        title="Execution strategies"
        description="Reward combines task outcome, human rating, latency, and cost. LLM self-scores are excluded."
      >
        <Table
          head={[
            "Strategy",
            "Configuration",
            { label: "Chosen", num: true },
            { label: "Rewarded", num: true },
            { label: "Avg reward", num: true },
          ]}
          rows={["economy", "balanced", "thorough"].map((arm) => {
            const rows = p.decisions.filter((d) => d.arm === arm);
            const n = rows.reduce((a, d) => a + d.count, 0);
            const rw = rows.reduce((a, d) => a + d.rewarded, 0);
            const avg = rw
              ? rows.reduce((a, d) => a + (d.avg_reward ?? 0) * d.rewarded, 0) / rw
              : null;
            return [
              <span key="a" className="font-semibold text-ink">
                {arm.charAt(0).toUpperCase() + arm.slice(1)}
              </span>,
              <span key="m" className="text-ink-secondary">
                {humanize(ARM_LABEL[arm]?.split(": ")[1])}
              </span>,
              fmtNum(n),
              fmtNum(rw),
              avg == null ? "–" : <span className="font-semibold text-ink">{avg.toFixed(3)}</span>,
            ];
          })}
        />
      </Section>

      <Section
        title="Trained policies"
        description="Doubly robust off-policy estimates (95% bootstrap CI) from logged decisions — not live A/B tests."
      >
        <Table
          head={[
            "Version",
            "Algorithm",
            "Status",
            { label: "DR estimate (95% CI)", num: true },
            { label: "Baseline DR", num: true },
            { label: "Trained", num: true },
          ]}
          rows={p.policies.map((x) => [
            <code key="v" className="text-[12.5px] font-medium text-ink">
              {x.version}
            </code>,
            POLICIES.find((k) => k.key === x.algorithm)?.label ?? x.algorithm,
            x.active ? (
              <span className="inline-flex items-center px-2 py-0.5 rounded bg-good-wash border border-good-border text-good-ink text-[12px] font-medium">
                Active
              </span>
            ) : (
              <span className="text-ink-muted text-[12.5px]">Inactive</span>
            ),
            x.ope ? ci(x.ope.policy.dr) : "–",
            x.ope ? x.ope.baseline.dr.value.toFixed(3) : "–",
            <span key="t" className="text-ink-muted">
              {fmtTime(x.created_at)}
            </span>,
          ])}
          empty="No policies trained yet. Training requires at least 50 rewarded decisions collected with ROUTING_EXPLORE_EPSILON > 0."
        />
      </Section>

      {p.simulation && (
        <Section
          title="Simulation check"
          description="Synthetic benchmark validating the bandit learners and OPE estimators."
        >
          <div className="space-y-4">
            <Notice tone="wait">
              <strong>Simulation data only.</strong> These metrics come from a synthetic environment with known rewards to verify the learning and OPE code — they are not evidence of live routing improvement.
            </Notice>

            <div className="grid gap-6 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)] items-start">
              {curve.length > 0 && (
                <Panel className="p-5">
                  <div className="mb-3">
                    <h3 className="text-[14px] font-[650] text-ink">
                      Cumulative regret vs oracle arm
                    </h3>
                    <p className="text-[12px] text-ink-muted">Lower is better</p>
                  </div>
                  <div className="h-72">
                    <ResponsiveContainer>
                      <LineChart data={curve} margin={{ left: -8, right: 16, top: 8 }}>
                        <CartesianGrid vertical={false} stroke="#eef2f6" />
                        <XAxis
                          dataKey="step"
                          tick={{ fontSize: 11.5, fill: "#64748b" }}
                          tickLine={false}
                          axisLine={{ stroke: "#e2e8f0" }}
                        />
                        <YAxis
                          tick={{ fontSize: 11.5, fill: "#64748b" }}
                          tickLine={false}
                          axisLine={false}
                        />
                        <Tooltip
                          contentStyle={{
                            background: "#090e1a",
                            border: "1px solid #22324f",
                            borderRadius: 8,
                            color: "#fff",
                            fontSize: 12.5,
                          }}
                          itemStyle={{ color: "#cbd5e1" }}
                          labelFormatter={(s) => `Step ${s}`}
                          formatter={(v, k) => [
                            Number(v).toFixed(2),
                            POLICIES.find((x) => x.key === k)?.label ?? String(k),
                          ]}
                        />
                        {POLICIES.filter((x) => x.key === "baseline" || online?.[x.key]).map(
                          (x) => (
                            <Line
                              key={x.key}
                              dataKey={x.key}
                              stroke={x.color}
                              strokeWidth={2.2}
                              dot={false}
                              strokeDasharray={"dash" in x ? x.dash : undefined}
                              isAnimationActive={false}
                            />
                          ),
                        )}
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                  <ul className="mt-4 pt-3 border-t border-rule-soft flex flex-wrap gap-x-5 gap-y-1.5 text-[12px] text-ink-secondary">
                    {POLICIES.filter((x) => x.key === "baseline" || online?.[x.key]).map((x) => (
                      <li key={x.key} className="inline-flex items-center gap-2">
                        <svg width="20" height="6" aria-hidden>
                          <line
                            x1="0"
                            x2="20"
                            y1="3"
                            y2="3"
                            stroke={x.color}
                            strokeWidth="2.5"
                            strokeDasharray={"dash" in x ? x.dash : undefined}
                          />
                        </svg>
                        <span>{x.label}</span>
                        {last?.[x.key] != null && (
                          <span className="font-semibold text-ink tnum">
                            {Number(last[x.key]).toFixed(1)}
                          </span>
                        )}
                      </li>
                    ))}
                  </ul>
                </Panel>
              )}

              <Table
                head={["Policy", { label: "True avg reward", num: true }]}
                rows={Object.entries(p.simulation.true_values).map(([k, v]) => [
                  <span key="k" className="font-medium text-ink">
                    {POLICIES.find((x) => x.key === k)?.label ?? k}
                  </span>,
                  <span key="v" className="font-semibold text-ink">
                    {v.toFixed(4)}
                  </span>,
                ])}
              />
            </div>
          </div>
        </Section>
      )}
    </div>
  );
}
