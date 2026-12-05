import type {
  Agent,
  AgentInput,
  Approval,
  ConnectionTest,
  Provider,
  ProviderInput,
  DirectoryListing,
  GitHubStatus,
  MonitoringSummary,
  Resources,
  Run,
  RunInput,
  Status,
  Team,
  ToolInfo,
  Workspace,
} from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new ApiError(0, "network_error", "Cannot reach the AgentForge backend. Is it running?");
  }
  if (response.status === 204) return undefined as T;
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error = (body as { error?: { code?: string; message?: string } } | null)?.error;
    throw new ApiError(
      response.status,
      error?.code ?? "http_error",
      error?.message ?? `Request failed with HTTP ${response.status}.`,
    );
  }
  return body as T;
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  body: body === undefined ? undefined : JSON.stringify(body),
});

export const api = {
  status: () => request<Status>("/api/v1/status"),

  listProviders: () => request<Provider[]>("/api/v1/providers"),
  createProvider: (input: ProviderInput) =>
    request<Provider>("/api/v1/providers", json("POST", input)),
  updateProvider: (id: string, input: ProviderInput) =>
    request<Provider>(`/api/v1/providers/${id}`, json("PUT", input)),
  deleteProvider: (id: string) => request<void>(`/api/v1/providers/${id}`, json("DELETE")),
  testProvider: (id: string) =>
    request<ConnectionTest>(`/api/v1/providers/${id}/test`, json("POST")),

  listRuns: () => request<Run[]>("/api/v1/runs"),
  getRun: (id: string) => request<Run>(`/api/v1/runs/${id}`),
  createRun: (input: RunInput) => request<Run>("/api/v1/runs", json("POST", input)),
  cancelRun: (id: string) => request<Run>(`/api/v1/runs/${id}/cancel`, json("POST")),
  runEventsUrl: (id: string) => `/api/v1/runs/${id}/events`,

  listWorkspaces: () => request<Workspace[]>("/api/v1/workspaces"),
  createWorkspace: (input: { name: string; path: string; create_folder?: boolean }) =>
    request<Workspace>("/api/v1/workspaces", json("POST", input)),
  renameWorkspace: (id: string, name: string) =>
    request<Workspace>(`/api/v1/workspaces/${id}`, json("PATCH", { name })),
  deleteWorkspace: (id: string) => request<void>(`/api/v1/workspaces/${id}`, json("DELETE")),
  browseFolders: (path?: string) =>
    request<DirectoryListing>(
      `/api/v1/workspaces/browse${path ? `?path=${encodeURIComponent(path)}` : ""}`,
    ),

  listTools: () => request<ToolInfo[]>("/api/v1/tools"),
  listAgents: () => request<Agent[]>("/api/v1/agents"),
  createAgent: (input: AgentInput) => request<Agent>("/api/v1/agents", json("POST", input)),
  updateAgent: (id: string, input: AgentInput) =>
    request<Agent>(`/api/v1/agents/${id}`, json("PUT", input)),
  deleteAgent: (id: string) => request<void>(`/api/v1/agents/${id}`, json("DELETE")),
  getTeam: () => request<Team>("/api/v1/team"),
  setTeam: (team: Team) => request<Team>("/api/v1/team", json("PUT", team)),

  githubStatus: () => request<GitHubStatus>("/api/v1/integrations/github"),
  githubConnect: (token: string) =>
    request<GitHubStatus>("/api/v1/integrations/github", json("PUT", { token })),
  githubDisconnect: () => request<void>("/api/v1/integrations/github", json("DELETE")),

  monitoringSummary: () => request<MonitoringSummary>("/api/v1/monitoring/summary"),
  resources: () => request<Resources>("/api/v1/monitoring/resources"),

  decideApproval: (id: string, decision: "approve" | "reject", reason?: string) =>
    request<Approval>(`/api/v1/approvals/${id}`, json("POST", { decision, reason: reason || null })),
};

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError || error instanceof Error) return error.message;
  return "Something went wrong.";
}

