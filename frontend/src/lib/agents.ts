/**
 * Agent identities. Each agent keeps the same hue everywhere (timeline, charts),
 * in this fixed order; hues were checked for colour-blind separation (see
 * docs/UI_DESIGN.md). Colour is never the only cue: names are always shown.
 */
export const AGENTS = [
  { id: "supervisor", label: "Supervisor", color: "#3b4a9e" },
  { id: "data_analyst", label: "Data analyst", color: "#0a9a82" },
  { id: "critic", label: "Critic", color: "#b4562f" },
  { id: "database", label: "Database", color: "#3f86c4" },
  { id: "report", label: "Report writer", color: "#8c7a1e" },
  { id: "research", label: "Researcher", color: "#9a4fb0" },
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
