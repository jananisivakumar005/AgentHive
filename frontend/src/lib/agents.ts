/**
 * Agent identities. Each agent keeps the same hue everywhere (timeline, charts,
 * plan DAG), in this fixed order. Colours are distinct, accessible on white
 * surfaces, and deliberately free of neon/purple clichés.
 */
export const AGENTS = [
  { id: "supervisor", label: "Supervisor", color: "#1e3a8a" },
  { id: "data_analyst", label: "Data analyst", color: "#0d9488" },
  { id: "critic", label: "Critic", color: "#c2410c" },
  { id: "database", label: "Database", color: "#0284c7" },
  { id: "report", label: "Report writer", color: "#a16207" },
  { id: "research", label: "Researcher", color: "#475569" },
] as const;

const BY_ID: Record<string, { label: string; color: string }> = Object.fromEntries(
  AGENTS.map((a) => [a.id, a]),
);

export const agentLabel = (id: string) => BY_ID[id]?.label ?? id.replaceAll("_", " ");
export const agentColor = (id: string) => BY_ID[id]?.color ?? "#7d8983";
export const agentOrder = (id: string) => {
  const i = AGENTS.findIndex((a) => a.id === id);
  return i < 0 ? AGENTS.length : i;
};

/** Execution strategies the router can pick between, in plain words. */
export const ARM_LABEL: Record<string, string> = {
  economy: "Economy: fast models, 1 revision",
  balanced: "Balanced: strong planner, 2 revisions",
  thorough: "Thorough: strong models, wider research",
};
