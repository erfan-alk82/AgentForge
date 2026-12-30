import type {
  Connections,
  BranchUpdate,
  ReviewDraft,
  AuditEntry,
  CommandRule,
  AddedTemplate,
  MemoryDetail,
  MemoryFilters,
  MemoryInput,
  MemoryItem,
  MemoryLink,
  MemoryLinkKind,
  MemoryList,
  Me,
  Member,
  ProductOwnerSettings,
  Project,
  ProjectRole,
  TierName,
  MemoryStatus,
  Recalled,
  Budgets,
  Agent,
  Chat,
  ChatDetail,
  ChatMessage,
  Permissions,
  AgentInput,
  AgentTemplate,
  Approval,
  BatchResult,
  InboxItem,
  ConnectionTest,
  ProjectTask,
  Provider,
  ProviderCapabilities,
  ProviderInput,
  ProviderKind,
  ProviderRegistry,
  DirectoryListing,
  FileList,
  FilePreview,
  FoundFiles,
  GitHubStatus,
  McpServer,
  McpServerInput,
  McpToolMode,
  PackageEvalResult,
  PackageInfo,
  PackagePreview,
  AgentTestResult,
  ModelParams,
  ProviderHealth,
  ProjectMemory,
  MonitoringSummary,
  Resources,
  RoutingReport,
  Run,
  Runner,
  Spec,
  RunInput,
  Skill,
  SkillCatalog,
  SkillInput,
  SkillPreview,
  SkillSource,
  SkillSourceInput,
  SkillSuggestion,
  SkillUpdate,
  SkillVersion,
  PublishInput,
  PublishResult,
  Status,
  Team,
  ToolInfo,
  Workflow,
  WorkflowInput,
  Workspace,
  WorkspaceOverview,
  ImportResult,
  BackupSchedule,
  BackupState,
  ErasePreview,
  EraseScope,
  PruneCounts,
  RetentionRules,
  DeployConfig,
  Deployment,
  MergePolicy,
  PrGranularity,
  PullRequestPreview,
  PullRequestTarget,
  Worker,
  PackageExport,
  PackageExportInput,
  EvalCase,
  PackageInstallOptions,
  Continuation,
  ContinueOptions,
  PausePolicy,
  LabelRule,
  Planning,
  LabelStatus,
  PullReview,
  PullStatus,
  FinishOptions,
  FinishPlan,
  FinishState,
  AttachedIssue,
  IssueClaim,
  IssueClaimPlan,
  IssueDetail,
  IssueTask,
  IssueWork,
  IssuePage,
  Repositories,
  RepoSettings,
} from "./types";

export const NETWORK_ERROR_MESSAGE = "Cannot reach the AgentForge backend. Is it running?";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    /** Extra data some errors carry, e.g. the findings of a skill scan. */
    readonly details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** Fired when the server asks for a sign-in (the session ended or never started). */
export const LOGIN_REQUIRED_EVENT = "agentforge:login-required";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new ApiError(0, "network_error", NETWORK_ERROR_MESSAGE);
  }
  if (response.status === 204) return undefined as T;
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error = (
      body as { error?: { code?: string; message?: string; details?: unknown } } | null
    )?.error;
    if (error?.code === "login_required") window.dispatchEvent(new Event(LOGIN_REQUIRED_EVENT));
    throw new ApiError(
      response.status,
      error?.code ?? "http_error",
      error?.message ?? `Request failed with HTTP ${response.status}.`,
      error?.details,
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

  me: () => request<Me>("/api/v1/auth/me"),
  login: (name: string, password: string) =>
    request<Me>("/api/v1/auth/login", json("POST", { name, password })),
  logout: () => request<void>("/api/v1/auth/logout", json("POST")),

  listSpecs: () => request<Spec[]>("/api/v1/specs"),
  createSpec: (body: { request: string; provider_id: string; workspace_id?: string }) =>
    request<Spec>("/api/v1/specs", json("POST", body)),
  answerSpec: (id: string, answers: string[]) =>
    request<Spec>(`/api/v1/specs/${id}/answers`, json("POST", { answers })),
  prototypeSpec: (id: string) => request<Spec>(`/api/v1/specs/${id}/prototype`, json("POST", {})),
  prototypeFeedback: (id: string, feedback: string) =>
    request<Spec>(`/api/v1/specs/${id}/feedback`, json("POST", { feedback })),
  writeSpec: (id: string) => request<Spec>(`/api/v1/specs/${id}/draft`, json("POST", {})),
  editSpec: (id: string, content: string) =>
    request<Spec>(`/api/v1/specs/${id}/content`, json("PUT", { content })),
  approveSpec: (id: string) => request<Spec>(`/api/v1/specs/${id}/approve`, json("POST", {})),
  rejectSpec: (id: string, reason: string) =>
    request<Spec>(`/api/v1/specs/${id}/reject`, json("POST", { reason })),
  implementSpec: (id: string) => request<Run>(`/api/v1/specs/${id}/implement`, json("POST", {})),
  listTasks: () => request<ProjectTask[]>("/api/v1/tasks"),
  startTask: (id: string) => request<ProjectTask>(`/api/v1/tasks/${id}/start`, json("POST", {})),
  releaseTask: (id: string) =>
    request<ProjectTask>(`/api/v1/tasks/${id}/release`, json("POST", {})),
  removeWorktree: (id: string, force: boolean) =>
    request<ProjectTask>(`/api/v1/tasks/${id}/worktree?force=${force}`, { method: "DELETE" }),
  runners: () => request<Runner[]>("/api/v1/runners"),
  shareProvider: (id: string, projectIds: string[]) =>
    request<Provider>(`/api/v1/providers/${id}/sharing`, json("PUT", { project_ids: projectIds })),
  projects: () => request<Project[]>("/api/v1/projects"),
  setShareTranscripts: (projectId: string, share: boolean) =>
    request<Project>(`/api/v1/projects/${projectId}`, json("PATCH", { share_transcripts: share })),
  setProductOwner: (projectId: string, settings: ProductOwnerSettings) =>
    request<Project>(`/api/v1/projects/${projectId}`, json("PATCH", settings)),
  setTierProviders: (projectId: string, tier_providers: Partial<Record<TierName, string>>) =>
    request<Project>(`/api/v1/projects/${projectId}`, json("PATCH", { tier_providers })),
  setProjectChecks: (projectId: string, commands: { test_command: string; lint_command: string }) =>
    request<Project>(`/api/v1/projects/${projectId}`, json("PATCH", commands)),
  deployConfig: (projectId: string) =>
    request<DeployConfig>(`/api/v1/projects/${projectId}/deploy`),
  setDeployConfig: (
    projectId: string,
    config: Partial<Omit<DeployConfig, "has_webhook">> & { webhook?: string },
  ) => request<DeployConfig>(`/api/v1/projects/${projectId}/deploy`, json("PUT", config)),
  deployments: (projectId: string) =>
    request<Deployment[]>(`/api/v1/projects/${projectId}/deployments`),
  requestRollback: (projectId: string) =>
    request<Deployment>(`/api/v1/projects/${projectId}/deployments/rollback`, { method: "POST" }),
  approveDeployment: (projectId: string, id: string) =>
    request<Deployment>(`/api/v1/projects/${projectId}/deployments/${id}/approve`, {
      method: "POST",
    }),
  rejectDeployment: (projectId: string, id: string) =>
    request<Deployment>(`/api/v1/projects/${projectId}/deployments/${id}/reject`, {
      method: "POST",
    }),
  setPullRequestSettings: (
    projectId: string,
    settings: {
      pr_granularity: PrGranularity;
      ci_fix_attempts: number;
      merge_policy: MergePolicy;
      protected_paths: string[];
    },
  ) => request<Project>(`/api/v1/projects/${projectId}`, json("PATCH", settings)),
  previewPullRequest: (taskId: string, target: PullRequestTarget) =>
    request<PullRequestPreview>(
      `/api/v1/tasks/${taskId}/pull-request/preview`,
      json("POST", target),
    ),
  publishPullRequest: (
    taskId: string,
    approved: Required<PullRequestTarget> & { digest: string },
  ) =>
    request<{ number: number; url: string; updated: boolean }>(
      `/api/v1/tasks/${taskId}/pull-request`,
      json("POST", approved),
    ),
  setCommandRules: (projectId: string, command_rules: CommandRule[]) =>
    request<Project>(`/api/v1/projects/${projectId}`, json("PATCH", { command_rules })),
  auditActions: () => request<AuditEntry[]>("/api/v1/audit?actions_only=true"),
  createProject: (name: string) => request<Project>("/api/v1/projects", json("POST", { name })),
  members: (projectId: string) => request<Member[]>(`/api/v1/projects/${projectId}/members`),
  setMember: (projectId: string, name: string, role: ProjectRole) =>
    request<Member[]>(`/api/v1/projects/${projectId}/members`, json("PUT", { name, role })),
  removeMember: (projectId: string, userId: string) =>
    request<void>(`/api/v1/projects/${projectId}/members/${userId}`, json("DELETE")),

  listProviders: () => request<Provider[]>("/api/v1/providers"),
  createProvider: (input: ProviderInput) =>
    request<Provider>("/api/v1/providers", json("POST", input)),
  updateProvider: (id: string, input: ProviderInput) =>
    request<Provider>(`/api/v1/providers/${id}`, json("PUT", input)),
  deleteProvider: (id: string) => request<void>(`/api/v1/providers/${id}`, json("DELETE")),
  providerRegistry: () => request<ProviderRegistry>("/api/v1/providers/registry"),
  resolveCapabilities: (kind: ProviderKind, baseUrl: string, model: string) =>
    request<ProviderCapabilities>(
      `/api/v1/providers/registry/resolve?${new URLSearchParams({ kind, base_url: baseUrl, model })}`,
    ),
  testProvider: (id: string) =>
    request<ConnectionTest>(`/api/v1/providers/${id}/test`, json("POST")),

  listMemory: (workspace: string, filters: MemoryFilters = {}) => {
    const params = new URLSearchParams({ workspace });
    for (const [key, value] of Object.entries(filters)) if (value) params.set(key, value);
    return request<MemoryList>(`/api/v1/memory?${params}`);
  },
  getMemory: (id: string, workspace?: string) => {
    const query = workspace ? `?${new URLSearchParams({ workspace })}` : "";
    return request<MemoryDetail>(`/api/v1/memory/${id}${query}`);
  },
  createMemory: (workspace: string, input: MemoryInput) =>
    request<MemoryItem>("/api/v1/memory", json("POST", { workspace, ...input })),
  updateMemory: (id: string, input: Partial<MemoryInput> & { status?: MemoryStatus }) =>
    request<MemoryItem>(`/api/v1/memory/${id}`, json("PATCH", input)),
  deleteMemory: (id: string) => request<void>(`/api/v1/memory/${id}`, json("DELETE")),
  linkMemory: (workspace: string, src: string, dst: string, kind: MemoryLinkKind) =>
    request<MemoryLink>("/api/v1/memory/links", json("POST", { workspace, src, dst, kind })),
  unlinkMemory: (id: string) => request<void>(`/api/v1/memory/links/${id}`, json("DELETE")),
  previewRecall: (workspace: string, text: string, paths: string[]) =>
    request<Recalled[]>("/api/v1/memory/recall", json("POST", { workspace, text, paths })),

  listRuns: () => request<Run[]>("/api/v1/runs"),
  getRun: (id: string) => request<Run>(`/api/v1/runs/${id}`),
  listWorkers: () => request<Worker[]>("/api/v1/workers"),
  createRun: (input: RunInput) => request<Run>("/api/v1/runs", json("POST", input)),
  cancelRun: (id: string) => request<Run>(`/api/v1/runs/${id}/cancel`, json("POST")),
  pauseRun: (id: string) => request<Run>(`/api/v1/runs/${id}/pause`, json("POST")),
  getPausePolicy: () => request<PausePolicy>("/api/v1/settings/pause"),
  setPausePolicy: (policy: PausePolicy) =>
    request<PausePolicy>("/api/v1/settings/pause", json("PUT", policy)),
  continuation: (id: string) => request<Continuation>(`/api/v1/runs/${id}/continuation`),
  resumeRun: (id: string, options: ContinueOptions = {}) =>
    request<Run>(`/api/v1/runs/${id}/resume`, json("POST", options)),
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
  listPackages: () => request<PackageInfo[]>("/api/v1/packages"),
  packageHub: () =>
    request<{ name: string; description: string; url: string }[]>("/api/v1/packages/hub"),
  previewPackage: (input: { source: string } | { document: string }) =>
    request<PackagePreview>("/api/v1/packages/preview", json("POST", input)),
  installPackage: (
    document: string,
    digest: string,
    acknowledged?: string,
    options: PackageInstallOptions = {},
  ) =>
    request<PackageInfo>(
      "/api/v1/packages",
      json("POST", { document, digest, acknowledged, ...options }),
    ),
  previousPackage: (name: string) =>
    request<{ document: string }>(`/api/v1/packages/${encodeURIComponent(name)}/previous`),
  checkPackageUpdate: (name: string) =>
    request<{ available: boolean; version: string; source: string }>(
      `/api/v1/packages/${encodeURIComponent(name)}/check-update`,
      json("POST"),
    ),
  agentEvals: (id: string) => request<{ cases: EvalCase[] }>(`/api/v1/agents/${id}/evals`),
  saveAgentEvals: (id: string, cases: EvalCase[]) =>
    request<{ cases: EvalCase[] }>(`/api/v1/agents/${id}/evals`, json("PUT", { cases })),
  runAgentEvals: (id: string, providerId: string) =>
    request<PackageEvalResult[]>(
      `/api/v1/agents/${id}/evals/run`,
      json("POST", { provider_id: providerId }),
    ),
  duplicateAgent: (id: string) => request<Agent>(`/api/v1/agents/${id}/duplicate`, json("POST")),
  duplicateWorkflow: (id: string) =>
    request<Workflow>(`/api/v1/workflows/${id}/duplicate`, json("POST")),
  removePackage: (name: string) =>
    request<void>(`/api/v1/packages/${encodeURIComponent(name)}`, json("DELETE")),
  runPackageEvals: (name: string, providerId: string) =>
    request<PackageEvalResult[]>(
      `/api/v1/packages/${encodeURIComponent(name)}/evals`,
      json("POST", { provider_id: providerId }),
    ),
  exportPackage: (input: PackageExportInput) =>
    request<PackageExport>("/api/v1/packages/export", json("POST", input)),
  tryAgentSettings: (input: {
    provider_id: string;
    prompt: string;
    instructions: string;
    params: ModelParams;
  }) => request<AgentTestResult>("/api/v1/agents/test", json("POST", input)),
  providerHealth: () => request<ProviderHealth[]>("/api/v1/provider-health"),
  checkProviderHealth: () =>
    request<ProviderHealth[]>("/api/v1/provider-health/check", json("POST")),
  agentTemplates: () => request<AgentTemplate[]>("/api/v1/agents/templates"),
  addAgentTemplate: (key: string) =>
    request<AddedTemplate>(`/api/v1/agents/templates/${encodeURIComponent(key)}`, json("POST")),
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
  createSkill: (input: SkillInput, acknowledged?: string) =>
    request<Skill>("/api/v1/skills", json("POST", { ...input, acknowledged })),
  updateSkill: (id: string, input: SkillInput, acknowledged?: string) =>
    request<Skill>(`/api/v1/skills/${id}`, json("PUT", { ...input, acknowledged })),
  deleteSkill: (id: string) => request<void>(`/api/v1/skills/${id}`, json("DELETE")),
  skillCatalog: (refresh = false) =>
    request<SkillCatalog>(`/api/v1/skills/catalog${refresh ? "?refresh=true" : ""}`),
  previewSkill: (name: string, source = "ecc", ref?: string) =>
    request<SkillPreview>(
      `/api/v1/skills/catalog/${encodeURIComponent(name)}?source=${encodeURIComponent(source)}` +
        (ref ? `&ref=${encodeURIComponent(ref)}` : ""),
    ),
  installSkill: (name: string, source = "ecc", ref?: string, acknowledged?: string) =>
    request<Skill>(
      "/api/v1/skills/install",
      json("POST", { name, source, ref: ref || null, acknowledged }),
    ),
  skillVersions: (id: string) =>
    request<SkillVersion[]>(`/api/v1/skills/${encodeURIComponent(id)}/versions`),
  rollbackSkill: (id: string, versionId: number, acknowledged?: string) =>
    request<Skill>(
      `/api/v1/skills/${encodeURIComponent(id)}/rollback`,
      json("POST", { version_id: versionId, acknowledged }),
    ),
  publishSkill: (id: string, input: PublishInput) =>
    request<PublishResult>(`/api/v1/skills/${encodeURIComponent(id)}/publish`, json("POST", input)),
  skillSuggestions: (workspaceId: string) =>
    request<SkillSuggestion[]>(
      `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/skill-suggestions`,
    ),
  dismissSkillSuggestion: (workspaceId: string, source: string, name: string) =>
    request<void>(
      `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/skill-suggestions/dismiss`,
      json("POST", { source, name }),
    ),
  listSkillSources: () => request<SkillSource[]>("/api/v1/skills/sources"),
  addSkillSource: (input: SkillSourceInput) =>
    request<SkillSource>("/api/v1/skills/sources", json("POST", input)),
  removeSkillSource: (id: string) =>
    request<void>(`/api/v1/skills/sources/${encodeURIComponent(id)}`, json("DELETE")),
  skillUpdates: () => request<SkillUpdate[]>("/api/v1/skills/updates"),
  updateSkillFromSource: (id: string, acknowledged?: string) =>
    request<Skill>(
      `/api/v1/skills/${encodeURIComponent(id)}/update`,
      json("POST", { acknowledged }),
    ),
  setTeam: (team: Team) => request<Team>("/api/v1/team", json("PUT", team)),

  listIssues: (repo: string, filters: Record<string, string>) =>
    request<IssuePage>(`/api/v1/repos/${repo}/issues?${new URLSearchParams(filters)}`),
  issueWork: (repo: string, number: number) =>
    request<IssueWork>(`/api/v1/repos/${repo}/issues/${number}/work`),
  addIssuesToBoard: (repo: string, numbers: number[], provider_id: string) =>
    request<IssueTask[]>(
      `/api/v1/repos/${repo}/issues/board`,
      json("POST", { numbers, provider_id }),
    ),
  planIssue: (repo: string, number: number, provider_id: string) =>
    request<{ spec_id: string }>(
      `/api/v1/repos/${repo}/issues/${number}/plan`,
      json("POST", { provider_id }),
    ),
  getIssue: (repo: string, number: number) =>
    request<IssueDetail>(`/api/v1/repos/${repo}/issues/${number}`),
  runIssues: (id: string) => request<AttachedIssue[]>(`/api/v1/runs/${id}/issues`),
  finishState: (id: string) => request<FinishState | null>(`/api/v1/runs/${id}/finish`),
  previewFinish: (id: string, options: FinishOptions) =>
    request<FinishPlan>(`/api/v1/runs/${id}/finish/preview`, json("POST", options)),
  finishRun: (id: string, options: FinishOptions, digest: string) =>
    request<FinishState>(`/api/v1/runs/${id}/finish`, json("POST", { ...options, digest })),
  pullStatus: (id: string) => request<PullStatus>(`/api/v1/runs/${id}/finish/status`),
  cleanUpRun: (id: string) =>
    request<void>(`/api/v1/runs/${id}/finish/cleanup`, { method: "POST" }),
  previewClaim: (repo: string, number: number, claim: IssueClaim) =>
    request<IssueClaimPlan>(
      `/api/v1/repos/${repo}/issues/${number}/claim/preview`,
      json("POST", claim),
    ),
  claimIssue: (repo: string, number: number, claim: IssueClaim, digest: string) =>
    request<unknown>(
      `/api/v1/repos/${repo}/issues/${number}/claim`,
      json("POST", { ...claim, digest }),
    ),
  previewUpdate: (id: string) =>
    request<BranchUpdate>(`/api/v1/runs/${id}/review/update-branch/preview`, { method: "POST" }),
  updateBranch: (id: string, digest: string) =>
    request<void>(`/api/v1/runs/${id}/review/update-branch`, json("POST", { digest })),
  resolveConflicts: (id: string, digest: string) =>
    request<Run>(`/api/v1/runs/${id}/review/update-branch/resolve`, json("POST", { digest })),
  abortUpdate: (id: string) =>
    request<void>(`/api/v1/runs/${id}/review/update-branch/abort`, { method: "POST" }),
  replyDrafts: (id: string) => request<Record<string, string>>(`/api/v1/runs/${id}/review/drafts`),
  draftReview: (repo: string, number: number, provider_id: string) =>
    request<ReviewDraft>(
      `/api/v1/repos/${repo}/pulls/${number}/review/draft`,
      json("POST", { provider_id }),
    ),
  postReview: (repo: string, number: number, sha: string, body: string) =>
    request<{ url: string }>(
      `/api/v1/repos/${repo}/pulls/${number}/review`,
      json("POST", { sha, body }),
    ),
  forgetApp: () => request<void>("/api/v1/integrations/github/app", { method: "DELETE" }),
  listConnections: () => request<Connections>("/api/v1/integrations/github/connections"),
  addConnection: (name: string, token: string) =>
    request<void>("/api/v1/integrations/github/connections", json("POST", { name, token })),
  removeConnection: (name: string) =>
    request<void>(`/api/v1/integrations/github/connections/${encodeURIComponent(name)}`, {
      method: "DELETE",
    }),
  useConnection: (repo: string, name: string | null) =>
    request<void>("/api/v1/integrations/github/connections/repo", json("PUT", { repo, name })),
  startApp: (origin: string, organization: string) =>
    request<{ action: string; manifest: string }>(
      "/api/v1/integrations/github/app/start",
      json("POST", { origin, organization }),
    ),
  completeApp: (code: string, state: string) =>
    request<void>("/api/v1/integrations/github/app/complete", json("POST", { code, state })),
  appInstallations: () =>
    request<{ id: number; account: string }[]>("/api/v1/integrations/github/app/installations"),
  useInstallation: (installation_id: number, name: string) =>
    request<void>("/api/v1/integrations/github/app/use", json("POST", { installation_id, name })),
  pullReview: (id: string) => request<PullReview>(`/api/v1/runs/${id}/review`),
  addressComments: (id: string, threads: number[], instructions: string) =>
    request<Run>(`/api/v1/runs/${id}/review/follow-up`, json("POST", { threads, instructions })),
  githubStatus: () => request<GitHubStatus>("/api/v1/integrations/github"),
  githubConnect: (token: string) =>
    request<GitHubStatus>("/api/v1/integrations/github", json("PUT", { token })),
  githubDisconnect: () => request<void>("/api/v1/integrations/github", json("DELETE")),
  webhookState: () => request<{ enabled: boolean }>("/api/v1/integrations/github/webhook"),
  setWebhook: (secret: string | null) =>
    request<{ enabled: boolean }>("/api/v1/integrations/github/webhook", json("PUT", { secret })),
  planning: (repo: string) => request<Planning>(`/api/v1/repos/${repo}/planning`),
  importPlanning: (
    repo: string,
    body: { provider_id: string; milestone?: number; epic?: number },
  ) => request<{ id: string }[]>(`/api/v1/repos/${repo}/planning/import`, json("POST", body)),
  labelRule: (repo: string) => request<LabelStatus>(`/api/v1/settings/github/repos/${repo}/label`),
  saveLabelRule: (repo: string, rule: LabelRule) =>
    request<LabelStatus>(`/api/v1/settings/github/repos/${repo}/label`, json("PUT", rule)),
  listRepositories: () => request<Repositories>("/api/v1/settings/github/repos"),
  availableRepositories: () =>
    request<{ repo: string; private: boolean }[]>("/api/v1/settings/github/available"),
  suggestedWorkspace: (repo: string) =>
    request<string | null>(
      `/api/v1/settings/github/suggested-workspace?repo=${encodeURIComponent(repo)}`,
    ),
  connectRepository: (repo: string, workspace: string | null) =>
    request<Repositories>("/api/v1/settings/github/repos", json("POST", { repo, workspace })),
  updateRepository: (repo: string, workspace: string | null, settings: RepoSettings) =>
    request<Repositories>(
      `/api/v1/settings/github/repos/${repo}`,
      json("PUT", { workspace, settings }),
    ),
  setRepositoryDefaults: (settings: RepoSettings) =>
    request<Repositories>("/api/v1/settings/github/defaults", json("PUT", settings)),
  checkRepository: (repo: string) =>
    request<Repositories>(`/api/v1/settings/github/repos/${repo}/check`, json("POST")),
  disconnectRepository: (repo: string) =>
    request<Repositories>(`/api/v1/settings/github/repos/${repo}`, json("DELETE")),

  listMcpServers: () => request<McpServer[]>("/api/v1/mcp/servers"),
  createMcpServer: (input: McpServerInput) =>
    request<McpServer>("/api/v1/mcp/servers", json("POST", input)),
  updateMcpServer: (id: string, input: McpServerInput) =>
    request<McpServer>(`/api/v1/mcp/servers/${id}`, json("PUT", input)),
  deleteMcpServer: (id: string) => request<void>(`/api/v1/mcp/servers/${id}`, json("DELETE")),
  discoverMcpTools: (id: string) =>
    request<McpServer>(`/api/v1/mcp/servers/${id}/discover`, json("POST")),
  setMcpToolModes: (id: string, modes: Record<string, McpToolMode>) =>
    request<McpServer>(`/api/v1/mcp/servers/${id}/tools`, json("PUT", { modes })),
  setMcpToolReadOnly: (id: string, readOnly: Record<string, boolean>) =>
    request<McpServer>(`/api/v1/mcp/servers/${id}/tools`, json("PUT", { read_only: readOnly })),
  projectmemPreset: () => request<{ available: boolean }>("/api/v1/mcp/presets/projectmem"),
  addProjectmemPreset: () => request<McpServer>("/api/v1/mcp/presets/projectmem", json("POST")),
  projectMemory: (workspaceId: string) =>
    request<ProjectMemory>(`/api/v1/workspaces/${workspaceId}/projectmem`),
  initProjectMemory: (workspaceId: string) =>
    request<ProjectMemory>(`/api/v1/workspaces/${workspaceId}/projectmem`, json("POST")),

  monitoringSummary: () => request<MonitoringSummary>("/api/v1/monitoring/summary"),
  resources: () => request<Resources>("/api/v1/monitoring/resources"),
  providerBudgets: () => request<Budgets>("/api/v1/monitoring/budgets"),
  routingReport: () => request<RoutingReport>("/api/v1/monitoring/routing"),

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

  getPermissions: () => request<Permissions>("/api/v1/settings/permissions"),
  setPermissions: (value: Permissions) =>
    request<Permissions>("/api/v1/settings/permissions", json("PUT", value)),

  exportData: (history: boolean) =>
    request<{ truncated: boolean }>(`/api/v1/data/export?history=${history}`),
  importData: (document: string, options: { applySettings: boolean; acknowledged?: string }) => {
    const query = new URLSearchParams({ apply_settings: String(options.applySettings) });
    if (options.acknowledged) query.set("acknowledged", options.acknowledged);
    return request<ImportResult>(`/api/v1/data/import?${query}`, {
      method: "POST",
      body: document,
    });
  },
  getRetention: () => request<RetentionRules>("/api/v1/data/retention"),
  previewRetention: (rules: RetentionRules) =>
    request<PruneCounts>("/api/v1/data/retention/preview", json("POST", rules)),
  setRetention: (rules: RetentionRules) =>
    request<PruneCounts>("/api/v1/data/retention", json("PUT", rules)),

  previewErase: (scope: EraseScope) => request<ErasePreview>(`/api/v1/data/erase?scope=${scope}`),
  erase: (scope: EraseScope, confirm: string) =>
    request<{ counts: Record<string, number> }>(
      "/api/v1/data/erase",
      json("POST", { scope, confirm }),
    ),
  getBackups: () => request<BackupState>("/api/v1/backups"),
  setBackupSchedule: (schedule: BackupSchedule) =>
    request<BackupState>("/api/v1/backups", json("PUT", schedule)),
  backUpNow: () => request<BackupState>("/api/v1/backups", json("POST")),

  approvalInbox: () => request<InboxItem[]>("/api/v1/approvals/inbox"),
  decideApprovals: (ids: string[], decision: "approve" | "reject", reason?: string) =>
    request<BatchResult[]>(
      "/api/v1/approvals/batch",
      json("POST", { approval_ids: ids, decision, reason: reason || null }),
    ),
  decideApproval: (id: string, decision: "approve" | "reject", reason?: string) =>
    request<Approval>(
      `/api/v1/approvals/${id}`,
      json("POST", { decision, reason: reason || null }),
    ),
};

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError || error instanceof Error) return error.message;
  return "Something went wrong.";
}

export type StreamHandlers = {
  onDelta: (text: string) => void;
  signal?: AbortSignal;
};

/**
 * Send a chat message and read the reply as it is written (Server-Sent Events).
 * Resolves with the saved messages; rejects with ApiError on failure.
 */
export async function streamChatMessage(
  chatId: string,
  content: string,
  { onDelta, signal }: StreamHandlers,
): Promise<{ user: ChatMessage; reply: ChatMessage }> {
  const response = await fetch(`/api/v1/chats/${chatId}/messages/stream`, {
    ...json("POST", { content }),
    // Without this the browser sends text/plain and the API rejects the body (422).
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    signal,
  });
  if (!response.ok || !response.body) {
    const body = await response.json().catch(() => null);
    const error = body?.error ?? {};
    throw new ApiError(
      response.status,
      error.code ?? "http_error",
      error.message ?? "Request failed.",
    );
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    let end: number;
    while ((end = buffer.indexOf("\n\n")) !== -1) {
      const block = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      const kind = /^event: (.+)$/m.exec(block)?.[1];
      const data = /^data: (.+)$/m.exec(block)?.[1];
      if (!kind || !data) continue;
      const payload = JSON.parse(data);
      if (kind === "delta") onDelta(String(payload.text ?? ""));
      else if (kind === "error") {
        throw new ApiError(502, payload.code ?? "provider_error", payload.message);
      } else if (kind === "done") return payload as { user: ChatMessage; reply: ChatMessage };
    }
  }
  throw new ApiError(502, "stream_ended", "The reply stopped before it finished. Try again.");
}
