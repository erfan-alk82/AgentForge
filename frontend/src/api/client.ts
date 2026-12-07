import type {
  Agent,
  Chat,
  ChatDetail,
  ChatMessage,
  AgentInput,
  Approval,
  ConnectionTest,
  Provider,
  ProviderInput,
  DirectoryListing,
  FileList,
  FilePreview,
  FoundFiles,
  GitHubStatus,
  MonitoringSummary,
  Resources,
  Run,
  RunInput,
  Skill,
  SkillCatalog,
  SkillInput,
  SkillPreview,
  Status,
  Team,
  ToolInfo,
  Workflow,
  WorkflowInput,
  Workspace,
  WorkspaceOverview,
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
  renameWorkspace: (id: string, name: string, isDefault = false) =>
    request<Workspace>(`/api/v1/workspaces/${id}`, json("PATCH", { name, is_default: isDefault })),
  cloneWorkspace: (input: { repo: string; parent: string; folder?: string; name?: string }) =>
    request<Workspace>("/api/v1/workspaces/clone", json("POST", input)),
  workspaceOverview: (id: string) =>
    request<WorkspaceOverview>(`/api/v1/workspaces/${id}/overview`),
  workspaceFiles: (id: string, path = "") =>
    request<FileList>(`/api/v1/workspaces/${id}/files?path=${encodeURIComponent(path)}`),
  workspaceFile: (id: string, path: string) =>
    request<FilePreview>(`/api/v1/workspaces/${id}/file?path=${encodeURIComponent(path)}`),
  findInWorkspace: (id: string, query: string) =>
    request<FoundFiles>(`/api/v1/workspaces/${id}/find?q=${encodeURIComponent(query)}`),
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

  listWorkflows: () => request<Workflow[]>("/api/v1/workflows"),
  createWorkflow: (input: WorkflowInput) =>
    request<Workflow>("/api/v1/workflows", json("POST", input)),
  updateWorkflow: (id: string, input: WorkflowInput) =>
    request<Workflow>(`/api/v1/workflows/${id}`, json("PUT", input)),
  deleteWorkflow: (id: string) => request<void>(`/api/v1/workflows/${id}`, json("DELETE")),
  makeDefaultWorkflow: (id: string) =>
    request<Workflow>(`/api/v1/workflows/${id}/default`, json("POST")),

  listSkills: () => request<Skill[]>("/api/v1/skills"),
  createSkill: (input: SkillInput) => request<Skill>("/api/v1/skills", json("POST", input)),
  updateSkill: (id: string, input: SkillInput) =>
    request<Skill>(`/api/v1/skills/${id}`, json("PUT", input)),
  deleteSkill: (id: string) => request<void>(`/api/v1/skills/${id}`, json("DELETE")),
  skillCatalog: (refresh = false) =>
    request<SkillCatalog>(`/api/v1/skills/catalog${refresh ? "?refresh=true" : ""}`),
  previewSkill: (name: string) =>
    request<SkillPreview>(`/api/v1/skills/catalog/${encodeURIComponent(name)}`),
  installSkill: (name: string) => request<Skill>("/api/v1/skills/install", json("POST", { name })),
  setTeam: (team: Team) => request<Team>("/api/v1/team", json("PUT", team)),

  githubStatus: () => request<GitHubStatus>("/api/v1/integrations/github"),
  githubConnect: (token: string) =>
    request<GitHubStatus>("/api/v1/integrations/github", json("PUT", { token })),
  githubDisconnect: () => request<void>("/api/v1/integrations/github", json("DELETE")),

  monitoringSummary: () => request<MonitoringSummary>("/api/v1/monitoring/summary"),
  resources: () => request<Resources>("/api/v1/monitoring/resources"),

  listChats: () => request<Chat[]>("/api/v1/chats"),
  createChat: (providerId: string) =>
    request<Chat>("/api/v1/chats", json("POST", { provider_id: providerId })),
  getChat: (id: string) => request<ChatDetail>(`/api/v1/chats/${id}`),
  updateChat: (id: string, patch: { title?: string; provider_id?: string }) =>
    request<Chat>(`/api/v1/chats/${id}`, json("PATCH", patch)),
  deleteChat: (id: string) => request<void>(`/api/v1/chats/${id}`, json("DELETE")),
  sendChatMessage: (id: string, content: string) =>
    request<{ user: ChatMessage; reply: ChatMessage }>(
      `/api/v1/chats/${id}/messages`,
      json("POST", { content }),
    ),

  decideApproval: (id: string, decision: "approve" | "reject", reason?: string) =>
    request<Approval>(`/api/v1/approvals/${id}`, json("POST", { decision, reason: reason || null })),
};

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError || error instanceof Error) return error.message;
  return "Something went wrong.";
}

