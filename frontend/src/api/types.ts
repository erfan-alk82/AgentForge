// Mirrors backend/agentforge/api/schemas.py. Keep in sync with the OpenAPI schema.

export type ProviderKind = "openai_compatible" | "anthropic";

export type RunMode = "single" | "team";

export type RunStatus = "running" | "awaiting_approval" | "completed" | "failed" | "cancelled";

export type ApprovalStatus = "pending" | "approved" | "rejected" | "expired";

export interface Status {
  version: string;
  provider_count: number;
  default_workspace: string;
  in_container: boolean;
  workspace_roots: string[];
}

export interface Provider {
  id: string;
  name: string;
  kind: ProviderKind;
  base_url: string;
  model: string;
  has_api_key: boolean;
  api_key_hint: string | null;
  created_at: string;
}

export interface ProviderInput {
  name: string;
  kind: ProviderKind;
  base_url: string;
  model: string;
  api_key?: string | null;
  clear_api_key?: boolean;
}

export interface ConnectionTest {
  ok: boolean;
  latency_ms: number;
  message: string;
}

export interface Run {
  id: string;
  task: string;
  provider_id: string;
  workspace: string;
  mode: RunMode;
  status: RunStatus;
  result: string | null;
  error: string | null;
  created_at: string;
  updated_at: string;
  input_tokens: number;
  output_tokens: number;
  agents: RunAgent[];
  parent_run_id: string | null;
  context_run_ids: string[];
}

export interface RunAgent {
  role: string;
  agent_id: string | null;
  name: string;
  provider_id: string;
  provider_name: string;
  model: string;
}

export interface RunEvent {
  seq: number;
  type: string;
  data: Record<string, unknown>;
  created_at: string;
}

export interface Approval {
  id: string;
  run_id: string;
  tool: string;
  arguments: Record<string, unknown>;
  status: ApprovalStatus;
  created_at: string;
  decided_at: string | null;
}

export const ACTIVE_STATUSES: ReadonlySet<RunStatus> = new Set(["running", "awaiting_approval"]);

export interface Workspace {
  id: string;
  name: string;
  path: string;
  is_default: boolean;
  created_at: string;
  last_used_at: string | null;
}

export interface DirectoryListing {
  path: string;
  parent: string | null;
  directories: { name: string; path: string }[];
  truncated: boolean;
}

export interface RunInput {
  task: string;
  provider_id: string;
  mode: RunMode;
  workspace_id: string | null;
  agent_id?: string | null;
  parent_run_id?: string | null;
  context_run_ids?: string[];
}

export type AgentRole = "planner" | "executor" | "reviewer";

export interface Agent {
  id: string;
  name: string;
  role: AgentRole;
  provider_id: string | null;
  instructions: string;
  tools: string[];
  max_steps: number;
  created_at: string;
}

export type AgentInput = Omit<Agent, "id" | "created_at">;

export type Team = Partial<Record<AgentRole, string>>;

export interface ToolInfo {
  name: string;
  description: string;
  requires_approval: boolean;
  integration: string | null;
}

export interface GitHubStatus {
  connected: boolean;
  login: string | null;
  token_hint: string | null;
}

export interface MonitoringSummary {
  total_runs: number;
  active_runs: number;
  pending_approvals: number;
  runs_by_status: Partial<Record<RunStatus, number>>;
  runs_by_mode: Partial<Record<RunMode, number>>;
  tokens: { input: number; output: number };
  by_provider: {
    provider_id: string | null;
    name: string;
    model: string;
    runs: number;
    input_tokens: number;
    output_tokens: number;
  }[];
  avg_duration_s: number | null;
  activity: { day: string; runs: number; failed: number; tokens: number }[];
  recent_failures: { id: string; task: string; error: string | null; at: string }[];
}

export interface Resources {
  cpu_percent: number;
  cpu_count: number;
  load_avg: number[] | null;
  memory: { total: number; used: number; percent: number };
  disks: { label: string; path: string; total: number; used: number; free: number; percent: number }[];
  process: { rss: number; threads: number; cpu_percent: number; uptime_s: number; children: number };
  active_runs: number;
  sampled_at: string;
}
