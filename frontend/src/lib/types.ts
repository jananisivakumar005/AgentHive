export type ExecStatus =
  | "queued" | "running" | "awaiting_approval" | "cancelling" | "cancelled"
  | "succeeded" | "partial" | "failed";

export interface Me { id: string; email: string; role: "viewer" | "analyst" | "admin" }

export interface TaskSummary {
  id: string; objective: string; status: ExecStatus; task_category: string | null;
  created_at: string; completed_at: string | null; est_cost_usd: string | number;
  tokens_in: number; tokens_out: number;
}

export interface Subtask {
  key: string; agent: string; description: string; status: string; attempts: number;
  depends_on: string[]; optional: boolean;
}

export interface TaskDetail extends TaskSummary {
  plan: { subtasks: { id: string; agent: string; description: string; depends_on: string[] }[] } | null;
  started_at: string | null; error: { code: string; message: string } | null;
  final_result: {
    outcome?: string; arm?: string; violations?: string[]; report_id?: string | null;
    approval?: { status: string; delivered?: boolean } | null;
  } | null;
  subtasks: Subtask[];
}

export interface Trace {
  agent_runs: { id: string; agent: string; subtask: string | null; attempt: number; status: string;
    summary: string | null; started_at: string; ended_at: string | null }[];
  tool_calls: { id: string; agent_run_id: string | null; server: string; tool: string; status: string; error_code: string | null;
    latency_ms: number; args: Record<string, unknown>; created_at: string }[];
  llm_calls: { agent_run_id: string | null; provider: string; model: string; tokens_in: number; tokens_out: number;
    cost_usd: number; latency_ms: number; fallback_used: boolean; created_at: string }[];
  evidence: { id: string; kind: string; source_ref: string; untrusted: boolean }[];
  guardrail_events: { layer: string; rule: string; action: string; created_at: string }[];
  approvals: { id: string; action: string; status: string }[];
}

export interface Approval {
  id: string; execution_id: string; action: string; justification: string; status: string;
  created_at: string; expires_at: string; decided_at: string | null; reason: string | null;
}

export interface ProgressEvent { id: string | null; type: string; ts: string; data: Record<string, unknown> }
