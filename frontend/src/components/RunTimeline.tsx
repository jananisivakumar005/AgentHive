import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { agentColor, agentLabel, agentOrder } from "../lib/agents";
import type { Trace } from "../lib/types";
import { fmtMs, statusLabel } from "./ui";

/**
 * Swimlane execution timeline: one lane per agent, a horizontal bar per run
 * (overlapping parallel subtasks pack cleanly into rows), and a thin mark under
 * each bar for every MCP tool call plotted at its recorded timestamp & latency.
 *
 * Bug fix vs previous UI: backend ToolCallStatus emits "succeeded" (not "ok"),
 * so tool marks now treat both "succeeded" and "ok" as healthy.
 */

const ROW_H = 30;
const LANE_PAD = 10;
const BAR_H = 13;
const TOOL_H = 5;
const AXIS_H = 26;

interface Mark {
  key: string;
  lane: number;
  row: number;
  t0: number;
  t1: number;
  kind: "run" | "tool";
  color: string;
  failed: boolean;
  waiting: boolean;
  lines: string[];
}

const ms = (s: string) => new Date(s).getTime();

function niceStep(span: number, width: number) {
  const target = span / Math.max(2, Math.min(6, Math.floor(width / 115)));
  const steps = [
    100, 250, 500, 1000, 2000, 5000, 10000, 15000, 30000, 60000, 120000, 300000, 600000, 1800000,
    3600000,
  ];
  return steps.find((s) => s >= target) ?? 3600000;
}

const axisLabel = (v: number, step: number) =>
  v === 0
    ? "0 s"
    : step >= 60000
      ? `${Math.round(v / 6000) / 10} min`
      : step >= 1000
        ? `${v / 1000} s`
        : `${v} ms`;

export function RunTimeline({ trace, live }: { trace: Trace; live: boolean }) {
  const wrap = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  const [now, setNow] = useState(() => Date.now());
  const [hover, setHover] = useState<{ m: Mark; x: number; y: number } | null>(null);

  useLayoutEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setWidth(Math.max(240, e.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    if (!live) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [live]);

  const { lanes, heights, tops, marks, t0, t1 } = useMemo(() => {
    const agents = [...new Set(trace.agent_runs.map((r) => r.agent))].sort(
      (a, b) => agentOrder(a) - agentOrder(b),
    );
    const laneOf = new Map(agents.map((a, i) => [a, i]));
    const runAgent = new Map(trace.agent_runs.map((r) => [r.id, r.agent]));
    const rowEnds: number[][] = agents.map(() => []);
    const rowOf = new Map<string, number>();
    const out: Mark[] = [];

    for (const r of [...trace.agent_runs].sort((x, y) => ms(x.started_at) - ms(y.started_at))) {
      const a = ms(r.started_at);
      const b = r.ended_at ? ms(r.ended_at) : live ? now : a;
      const lane = laneOf.get(r.agent)!;
      let row = rowEnds[lane].findIndex((end) => end <= a);
      if (row < 0) row = rowEnds[lane].push(0) - 1;
      rowEnds[lane][row] = Math.max(b, a + 1);
      rowOf.set(r.id, row);
      out.push({
        key: r.id,
        lane,
        row,
        t0: a,
        t1: Math.max(b, a + 1),
        kind: "run",
        color: agentColor(r.agent),
        failed: r.status === "failed",
        waiting: r.status === "needs_approval",
        lines: [
          `${agentLabel(r.agent)}${r.subtask ? ` · ${r.subtask}` : ""}${r.attempt > 1 ? ` · attempt ${r.attempt}` : ""}`,
          `${statusLabel(r.status)} · ${fmtMs(Math.max(0, b - a))}`,
          ...(r.summary
            ? [r.summary.length > 140 ? `${r.summary.slice(0, 140)}…` : r.summary]
            : []),
        ],
      });
    }

    for (const c of trace.tool_calls) {
      const agent = c.agent_run_id ? runAgent.get(c.agent_run_id) : undefined;
      if (agent === undefined) continue;
      const end = ms(c.created_at);
      const isOk = c.status === "succeeded" || c.status === "ok";
      out.push({
        key: c.id,
        lane: laneOf.get(agent)!,
        row: rowOf.get(c.agent_run_id!) ?? 0,
        t0: end - c.latency_ms,
        t1: end,
        kind: "tool",
        color: "#0f172a",
        failed: !isOk,
        waiting: false,
        lines: [
          `${c.server} / ${c.tool}`,
          `${statusLabel(c.status)}${c.error_code ? ` (${c.error_code})` : ""} · ${fmtMs(c.latency_ms)}`,
        ],
      });
    }

    const starts = out.map((m) => m.t0);
    const ends = out.map((m) => m.t1);
    const heights = rowEnds.map((rows) => Math.max(1, rows.length) * ROW_H + LANE_PAD * 2);
    const tops = heights.map((_, i) => heights.slice(0, i).reduce((acc, h) => acc + h, 0));
    return {
      lanes: agents,
      heights,
      tops,
      marks: out,
      t0: Math.min(...starts),
      t1: Math.max(...ends),
    };
  }, [trace, live, now]);

  if (!marks.length) {
    return (
      <div className="py-8 text-center text-[13.5px] text-ink-muted">
        {live ? "Waiting for the supervisor to start…" : "No agent activity was recorded for this task."}
      </div>
    );
  }

  const span = Math.max(t1 - t0, 1000);
  const x = (t: number) => ((t - t0) / span) * width;
  const step = niceStep(span, width);
  const ticks: number[] = [];
  for (let v = 0; v <= span; v += step) ticks.push(v);
  const plotH = tops[tops.length - 1] + heights[heights.length - 1];
  const height = plotH + AXIS_H;

  return (
    <figure>
      <div className="grid grid-cols-[118px_minmax(0,1fr)] sm:grid-cols-[148px_minmax(0,1fr)]">
        <ul aria-hidden className="text-[13px] font-medium text-ink">
          {lanes.map((a, i) => (
            <li
              key={a}
              style={{ height: heights[i] }}
              className="flex items-center gap-2.5 pr-3 border-b border-rule-soft last:border-b-0"
            >
              <span
                className="size-2.5 rounded-[3px] shrink-0"
                style={{ background: agentColor(a) }}
              />
              <span className="truncate">{agentLabel(a)}</span>
            </li>
          ))}
        </ul>

        <div ref={wrap} className="relative min-w-0">
          <svg
            width={width}
            height={height}
            role="group"
            aria-label={`Timeline of ${lanes.length} agents over ${fmtMs(span)}.`}
            onMouseLeave={() => setHover(null)}
          >
            <defs>
              <pattern
                id="fail-hatch"
                width="6"
                height="6"
                patternUnits="userSpaceOnUse"
                patternTransform="rotate(45)"
              >
                <rect width="6" height="6" fill="#fef2f2" />
                <line x1="0" y1="0" x2="0" y2="6" stroke="#dc2626" strokeWidth="2.2" />
              </pattern>
            </defs>

            {ticks.map((v) => (
              <g key={v}>
                <line
                  x1={x(t0 + v)}
                  x2={x(t0 + v)}
                  y1={0}
                  y2={plotH}
                  stroke="#eef2f6"
                  strokeDasharray="3 3"
                />
                {x(t0 + v) < width - 38 && (
                  <text
                    x={x(t0 + v) + 4}
                    y={plotH + 17}
                    fontSize="11"
                    fill="#64748b"
                    className="tnum"
                  >
                    {axisLabel(v, step)}
                  </text>
                )}
              </g>
            ))}

            {lanes.map((a, i) => (
              <line
                key={a}
                x1={0}
                x2={width}
                y1={tops[i] + heights[i] - 0.5}
                y2={tops[i] + heights[i] - 0.5}
                stroke={i === lanes.length - 1 ? "#cbd5e1" : "#eef2f6"}
              />
            ))}

            {marks.map((m) => {
              const mx = x(m.t0);
              const mw = Math.max(m.kind === "run" ? 5 : 3, x(m.t1) - mx);
              const rowTop = tops[m.lane] + LANE_PAD + m.row * ROW_H;
              const y = m.kind === "run" ? rowTop + 2 : rowTop + 2 + BAR_H + 4;
              const h = m.kind === "run" ? BAR_H : TOOL_H;
              const show = (e: { clientX: number; clientY: number }) => {
                const r = wrap.current!.getBoundingClientRect();
                setHover({ m, x: e.clientX - r.left, y: e.clientY - r.top });
              };
              const isHover = hover?.m.key === m.key;
              return (
                <g
                  key={m.key}
                  tabIndex={0}
                  role="img"
                  aria-label={m.lines.join(". ")}
                  onMouseMove={show}
                  onFocus={() => setHover({ m, x: mx + mw / 2, y })}
                  onBlur={() => setHover(null)}
                  className="outline-none cursor-default"
                >
                  <rect x={mx - 3} y={y - 4} width={mw + 6} height={h + 8} fill="transparent" />
                  <rect
                    x={mx}
                    y={y}
                    width={mw}
                    height={h}
                    rx={m.kind === "run" ? 3 : 1.5}
                    fill={
                      m.failed
                        ? m.kind === "run"
                          ? "url(#fail-hatch)"
                          : "#dc2626"
                        : m.color
                    }
                    fillOpacity={m.kind === "run" && m.waiting ? 0.35 : 1}
                    stroke={
                      m.waiting
                        ? "#d97706"
                        : m.failed && m.kind === "run"
                          ? "#dc2626"
                          : isHover
                            ? "#0f172a"
                            : "none"
                    }
                    strokeWidth={m.waiting || isHover ? 1.5 : 1}
                  />
                </g>
              );
            })}
          </svg>

          {hover && (
            <div
              className="pointer-events-none absolute z-20 max-w-72 rounded-lg bg-navy-950 text-white text-[12.5px] leading-snug px-3.5 py-2.5 shadow-xl border border-navy-700"
              style={{
                left: Math.max(0, Math.min(hover.x + 12, width - 250)),
                top: hover.y + 14,
              }}
            >
              <div className="font-semibold text-white">{hover.m.lines[0]}</div>
              {hover.m.lines.slice(1).map((l) => (
                <div key={l} className="text-slate-300 mt-0.5">
                  {l}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <figcaption className="mt-4 pt-3 border-t border-rule-soft flex flex-wrap items-center gap-x-6 gap-y-2 text-[12px] text-ink-secondary">
        <span className="inline-flex items-center gap-2">
          <span className="w-5 h-2.5 rounded-[3px] bg-accent" />
          Agent run
        </span>
        <span className="inline-flex items-center gap-2">
          <span className="w-4 h-1.5 rounded-[1px] bg-navy-900" />
          MCP tool call (duration)
        </span>
        <span className="inline-flex items-center gap-2">
          <span className="w-5 h-2.5 rounded-[3px] border border-bad bg-[repeating-linear-gradient(45deg,#dc2626_0_2px,#fef2f2_2px_4px)]" />
          Failed
        </span>
        <span className="inline-flex items-center gap-2">
          <span className="w-5 h-2.5 rounded-[3px] border-[1.5px] border-signal bg-signal-wash" />
          Awaiting approval
        </span>
      </figcaption>
    </figure>
  );
}
