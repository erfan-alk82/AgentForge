// Mirrors backend/agentforge/api/schemas.py. Keep in sync with the OpenAPI schema.

export type ProviderKind = "openai_compatible" | "anthropic";

export type RunStatus = "running" | "awaiting_approval" | "completed" | "failed" | "cancelled";

export type ApprovalStatus = "pending" | "approved" | "rejected" | "expired";

export interface Status {
  version: string;
  provider_count: number;
  default_workspace: string;
  in_container: boolean;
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
  status: RunStatus;
  result: string | null;
  error: string | null;
  created_at: string;
  updated_at: string;
  input_tokens: number;
  output_tokens: number;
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
