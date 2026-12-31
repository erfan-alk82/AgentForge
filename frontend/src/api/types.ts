// Mirrors backend/agentforge/api/schemas.py. Keep in sync with the OpenAPI schema.

export type ProviderKind = "openai_compatible" | "anthropic" | "litellm";

export type RunMode = "single" | "team";
export type PermissionMode = "ask" | "auto" | "off";

/** What agents may do without asking (file changes, commands, GitHub actions). */
export interface Permissions {
  files: PermissionMode;
  commands: PermissionMode;
  github: PermissionMode;
}

export type RunStatus = "running" | "awaiting_approval" | "completed" | "failed" | "cancelled";

export type ApprovalStatus = "pending" | "approved" | "rejected" | "expired";

export interface Status {
  version: string;
  provider_count: number;
  default_workspace: string;
  in_container: boolean;
  workspace_roots: string[];
  /** The optional LiteLLM adapter is installed on the server. */
  litellm_available: boolean;
  /** How commands are isolated. "none": they run as the server's user. */
  command_sandbox?: "none";
  /** How a command and what it started are stopped. */
  command_cleanup?: string;
}

export interface Provider {
  id: string;
  name: string;
  kind: ProviderKind;
  base_url: string;
  model: string;
  has_api_key: boolean;
  api_key_hint: string | null;
  /** Users mode: whether you own this key, and whether your current project may use it. */
  can_manage?: boolean;
  can_share?: boolean;
  shared_here?: boolean;
  shared_projects?: string[];
  created_at: string;
  /** The user's own values, as saved. */
  overrides: ModelCapabilities;
  /** The user's values, then the registry; null = unknown. */
  capabilities: ProviderCapabilities;
  limits: ProviderLimits;
  /** Used for tasks when this provider's quota, credit or budget runs out. */
  fallback_provider_id: string | null;
}

/** Budgets and request rate for one provider; null = no limit. Days are UTC; costs USD. */
export interface ProviderLimits {
  requests_per_minute: number | null;
  tokens_per_day: number | null;
  cost_per_day: number | null;
  tokens_per_run: number | null;
  cost_per_run: number | null;
}

export interface ProviderUsage {
  requests: number;
  input_tokens: number;
  output_tokens: number;
  cost: number;
}

export interface ProviderBudget {
  provider_id: string;
  name: string;
  model: string;
  limits: ProviderLimits;
  today: ProviderUsage;
  /** Whether costs can be counted (the model's prices are known). */
  priced: boolean;
}

export interface Budgets {
  day: string;
  providers: ProviderBudget[];
}

/** One kind of task on one model tier; costs are USD, null = the prices are unknown. */
export interface RoutingRow {
  kind: string;
  tier: string;
  models: string[];
  tasks: number;
  passed: number;
  checked: number;
  attempts: number;
  input_tokens: number;
  output_tokens: number;
  cost: number | null;
  cost_per_completed: number | null;
}

export interface RoutingReport {
  totals: {
    tasks: number;
    completed: number;
    cost: number | null;
    cost_per_completed: number | null;
  };
  rows: RoutingRow[];
  suggestions: { kind: string; current: string; suggested: string; reason: string }[];
}

/** What a model can do; null = unknown. Prices are USD per million tokens. */
export interface ModelCapabilities {
  context_window: number | null;
  max_output_tokens: number | null;
  tool_calling: boolean | null;
  vision: boolean | null;
  streaming: boolean | null;
  input_price: number | null;
  output_price: number | null;
}

export interface ProviderCapabilities extends ModelCapabilities {
  local: boolean;
  preset: string | null;
  known_model: string | null;
  /** Where each known value came from: "override", "registry" or "local". */
  sources: Record<string, string>;
  prices_as_of: string | null;
  pricing_url: string | null;
  note: string | null;
  warnings: string[];
}

export interface ProviderPreset {
  key: string;
  label: string;
  kind: ProviderKind;
  base_url: string;
  default_model: string;
  needs_key: boolean;
  local: boolean;
  vendor: string | null;
  docs_url: string | null;
}

export interface ProviderRegistry {
  note: string;
  vendors: { id: string; label: string; pricing_url: string; prices_as_of: string }[];
  presets: ProviderPreset[];
  models: (ModelCapabilities & { id: string; vendor: string; note: string | null })[];
}

export interface ProviderInput {
  name: string;
  kind: ProviderKind;
  base_url: string;
  model: string;
  api_key?: string | null;
  clear_api_key?: boolean;
  /** Your own values; they win over the registry. Omitted fields stay unknown. */
  capabilities?: Partial<ModelCapabilities>;
  limits?: Partial<ProviderLimits>;
  fallback_provider_id?: string | null;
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
  workflow_id: string | null;
  workflow_name: string | null;
  skills: string[];
  files: string[];
  permissions: Permissions;
  /** Workflow hand-offs as the run used them: [source node, target node]. */
  edges: [string, string][];
  /** Stopped with saved progress; POST .../resume continues it. */
  resumable?: boolean;
  error_code?: string | null;
  suggestion?: string | null;
  /** Set while a stopped task waits for a person or time; status stays "failed". */
  paused?: { reason: string; at: string; until: string | null } | null;
}

export interface PausePolicy {
  enabled: boolean;
  auto_continue: boolean;
  max_attempts: number;
  max_hours: number;
}

export interface ContinueOptions {
  provider_id?: string;
  scope?: "all" | "failing";
  max_steps?: number;
  instruction?: string;
  permissions?: Permissions;
  accept_changes?: boolean;
}

export interface Continuation {
  next_retry_at?: string | null;
  can_continue: boolean;
  why_not: string | null;
  error_code: string | null;
  error: string | null;
  suggestion: string | null;
  steps: { node: string; name: string; state: "finished" | "stopped" | "pending" }[];
  changed_files: string[];
  changed_count: number;
  folder_checked: boolean;
}

export interface RunAgent {
  role: string;
  agent_id: string | null;
  name: string;
  provider_id: string;
  provider_name: string;
  model: string;
  node_id: string | null;
  job: string;
  /** Why this provider was picked from the agent's requirements, if it was. */
  selection?: string | null;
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

/** A pending approval with what is needed to decide it (GET /approvals/inbox). */
export interface InboxItem extends Approval {
  approval_reason?: string | null;
  run_task: string;
  workspace: string;
  run_status: RunStatus;
  agent: string | null;
  /** The asking agent's name (parallel workflow branches can share a role). */
  agent_name?: string | null;
  node: string | null;
  /** Diff for file changes, when the tool has one. */
  preview: string | null;
  /** Past trouble with the file, from project memory. */
  warnings?: string[];
}

export interface BatchResult {
  approval_id: string;
  ok: boolean;
  status: ApprovalStatus | null;
  error: string | null;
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

export type TierName = "local" | "economy" | "mid" | "strong";
export type ModelTier = "default" | TierName;
export type AskLevel = "ask_first" | "ask_when_unclear" | "autonomous";

export interface ProductOwnerSettings {
  product_owner_agent_id: string | null;
  po_instructions: string;
  po_model_tier: ModelTier;
  po_ask_level: AskLevel;
}

export interface Runner {
  id: string;
  name: string;
  system: string;
  mine: boolean;
  online: boolean;
}

export interface Worker {
  id: string;
  label: string;
  enabled: boolean;
  installed: boolean;
  requires: string;
}

export interface PackageExportInput {
  name: string;
  version?: string;
  description?: string;
  author?: string;
  license?: string;
  changelog?: string;
  agent_ids?: string[];
  workflow_ids?: string[];
  mcp_server_ids?: string[];
}

export interface PackageExport {
  document: string;
  agents: string[];
  workflows: string[];
  skills: string[];
  warnings: { where: string; what: string }[];
}

export interface RunInput {
  issues?: IssueRef[];
  /** An external CLI for a single task. Omitted: the built-in loop. */
  worker?: string;
  runner_id?: string;
  task: string;
  provider_id: string;
  mode: RunMode;
  workspace_id: string | null;
  agent_id?: string | null;
  parent_run_id?: string | null;
  context_run_ids?: string[];
  workflow_id?: string | null;
  skills?: string[];
  /** Workspace-relative files to give the agents. */
  files?: string[];
  /** Files from the user's computer, saved into the workspace. */
  uploads?: { name: string; content_base64: string }[];
  /** Null or omitted: the saved defaults. */
  permissions?: Permissions | null;
}

export interface Chat {
  id: string;
  title: string;
  provider_id: string;
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | string;
  content: string;
  created_at: string;
  input_tokens: number;
  output_tokens: number;
}

export interface ChatDetail extends Chat {
  messages: ChatMessage[];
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
  description: string;
  skills: string[];
  requirements: ModelRequirements;
  params?: ModelParams;
  /** Providers to try, in order, when the agent's model can't answer. */
  fallback_provider_ids?: string[];
  /** The model tier this agent asks for; the project decides which model that is. */
  tier?: ModelTier;
}

/** How an agent calls its model. Unset values use the provider's defaults. */
export interface ModelParams {
  temperature?: number | null;
  max_output_tokens?: number | null;
  context_limit?: number | null;
  truncation?: "drop_oldest" | "trim_tool_output" | "summarize" | "error";
  reasoning_effort?: "low" | "medium" | "high" | null;
}

export interface PackageInfo {
  /** What it needs that is not set up here. */
  missing?: PackageNeed[];
  name: string;
  version: string;
  description: string;
  author: string;
  license: string;
  digest: string;
  signature: "unsigned" | "valid" | "invalid" | "unverifiable";
  fingerprint: string | null;
  changelog: { version: string; notes: string }[];
  agents: {
    key: string;
    name: string;
    role: AgentRole;
    description: string;
    instructions: string;
    tools: { name: string; requires_approval: boolean }[];
    recommended_permissions: { files: string; commands: string; github: string };
    evals: number;
  }[];
  skills: {
    key: string;
    name: string;
    description: string;
    body: string;
    findings: SkillFinding[];
  }[];
  workflows: { key: string; name: string; steps: number }[];
  /** Only on installed packages. */
  has_previous?: boolean;
  has_source?: boolean;
}

export interface PackageChange {
  key: string;
  name: string;
  status: "new" | "changed" | "unchanged" | "removed";
  edited: boolean;
  fields: string[];
  added_tools: string[];
}

export interface PackageNeed {
  kind: string;
  name: string;
  detail: string;
}

export interface PackagePreview {
  missing?: PackageNeed[];
  package: PackageInfo;
  document: string;
  installed?: {
    version: string;
    agents: PackageChange[];
    workflows: PackageChange[];
    skills?: PackageChange[];
  } | null;
}

export type PackageChoice = "keep" | "theirs" | "both";

export interface PackageInstallOptions {
  agents?: string[];
  workflows?: string[];
  agent_choices?: Record<string, PackageChoice>;
  workflow_choices?: Record<string, PackageChoice>;
  models?: Record<string, string>;
  source?: string;
}

export interface EvalCase {
  name: string;
  prompt: string;
  expect: string[];
  reject: string[];
}

export interface PackageEvalResult {
  agent: string;
  name: string;
  passed: boolean;
  detail: string;
}

export interface AgentTestResult {
  ok: boolean;
  latency_ms: number;
  message: string;
  input_tokens?: number;
  output_tokens?: number;
}

export interface ProviderHealth {
  provider_id: string;
  status: "unknown" | "healthy" | "degraded" | "down";
  message: string;
  checked_at: string | null;
  latency_ms: number | null;
  consecutive_failures: number;
  circuit_open: boolean;
}

/** What an agent needs from its model; used to pick a provider when none is fixed. */
export interface ModelRequirements {
  tool_calling: boolean;
  min_context: number | null;
  /** USD per 1M input tokens. */
  max_input_price: number | null;
  local_only: boolean;
}

export type AgentInput = Omit<Agent, "id" | "created_at">;

/** A ready-made agent the user can add in one click. */
export interface AgentTemplate {
  key: string;
  name: string;
  role: AgentRole;
  description: string;
  instructions: string;
  tools: string[];
  max_steps: number;
  suggested_skills: string[];
  read_only: boolean;
}

export interface AddedTemplate {
  agent: Agent;
  attached_skills: string[];
  missing_skills: string[];
}

export interface WorkflowNode {
  id: string;
  agent_id: string;
  job: string;
  x: number;
  y: number;
}

export interface WorkflowEdge {
  source: string;
  target: string;
}

export interface Workflow {
  id: string;
  name: string;
  description: string;
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
  delegation: boolean;
  is_default: boolean;
  created_at: string;
  updated_at: string;
}

export type WorkflowInput = Pick<
  Workflow,
  "name" | "description" | "nodes" | "edges" | "delegation"
>;

export interface Skill {
  id: string;
  name: string;
  description: string;
  body: string;
  /** "ecc", "custom" or the id of a skill source. */
  source: string;
  source_url: string | null;
  /** Commit (GitHub) or version (registry) it was installed from. */
  source_ref: string | null;
  author: string | null;
  license: string | null;
  /** Installed at a tag or commit the user chose; update checks skip it. */
  pinned: boolean;
  installed_at: string;
}

/** An earlier version of an installed skill, kept for rollback. */
export interface SkillVersion {
  id: number;
  saved_at: string;
  source: string;
  source_ref: string | null;
  description: string;
  body: string;
}

export interface PublishInput {
  repo: string;
  branch?: string;
  path?: string;
  message?: string;
}

export interface PublishResult {
  url: string;
  commit: string | null;
  created: boolean;
}

export type SkillSourceKind = "github" | "folder" | "registry";

export interface SkillSource {
  id: string;
  name: string;
  kind: SkillSourceKind;
  location: string;
  ref: string;
  path: string;
  builtin: boolean;
  url: string;
  /** Catalogue responses only: skills listed, or why the source failed. */
  count: number | null;
  error: string | null;
}

export interface SkillSourceInput {
  name: string;
  kind: SkillSourceKind;
  location: string;
  ref?: string;
  path?: string;
}

export interface CatalogSkill {
  source: string;
  name: string;
  url: string;
  description: string;
  author: string | null;
  license: string | null;
  tags: string[];
  /** Only registries report these. */
  updated_at: string | null;
  popularity: number | null;
  installed: boolean;
}

export interface SkillUpdate {
  skill_id: string;
  source: string;
  current_ref: string | null;
  latest_ref: string | null;
}

export type SkillInput = Pick<Skill, "name" | "description" | "body">;

export interface SkillCatalog {
  repo: string;
  ref: string;
  url: string;
  sources: SkillSource[];
  skills: CatalogSkill[];
}

export interface SkillFinding {
  /** "high" needs an explicit confirmation before saving; the others only inform. */
  severity: "high" | "medium" | "low";
  reason: string;
  excerpt: string;
  /** Packages only: which of their skills it is in. */
  skill?: string;
}

export interface SkillSuggestion {
  source: string;
  name: string;
  description: string;
  /** What in the workspace made this skill fit. */
  reason: string;
}

export interface SkillPreview {
  source: string;
  name: string;
  description: string;
  body: string;
  url: string;
  ref: string | null;
  author: string | null;
  license: string | null;
  tags: string[];
  /** What the skill asks agents to do that deserves a look (it is never executed). */
  warnings: string[];
  findings: SkillFinding[];
  installed: boolean;
}

export interface WorkspaceOverview {
  exists: boolean;
  stats: {
    files: number;
    dirs: number;
    bytes: number;
    extensions: { extension: string; files: number; bytes: number }[];
    truncated: boolean;
    engine: string;
  } | null;
  git: {
    branch: string | null;
    changed_files: number;
    last_commit: { sha: string; subject: string; date: string } | null;
    remote: string | null;
    repository_root: string | null;
  } | null;
  run_count: number;
  last_run_at: string | null;
  recent_runs: Run[];
}

export interface FileEntry {
  name: string;
  path: string;
  kind: "dir" | "file";
  size: number | null;
  modified: string | null;
}

export interface FileList {
  path: string;
  entries: FileEntry[];
  truncated: boolean;
}

export interface FilePreview {
  path: string;
  size: number;
  text: string | null;
  truncated: boolean;
  binary: boolean;
}

export interface FoundFiles {
  paths: string[];
  truncated: boolean;
  engine: string;
}

export type Team = Partial<Record<AgentRole, string>>;

export interface ToolInfo {
  name: string;
  description: string;
  requires_approval: boolean;
  integration: string | null;
}

export type McpToolMode = PermissionMode;

export interface McpTool {
  name: string;
  description: string;
  input_schema: Record<string, unknown>;
  mode: McpToolMode;
  /** Also offered to planners and reviewers. */
  read_only: boolean;
}

export interface ProjectMemory {
  /** projectmem is installed in the backend. */
  available: boolean;
  /** The workspace has a .projectmem folder. */
  initialized: boolean;
  summary: string | null;
}

export interface McpServer {
  id: string;
  name: string;
  command: string;
  args: string[];
  /** Names only: values are write-only. */
  env_names: string[];
  enabled: boolean;
  tools: McpTool[];
  record_outcomes: boolean;
  last_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface McpServerInput {
  /** Omit to keep the saved choice. */
  record_outcomes?: boolean;
  name: string;
  command: string;
  args: string[];
  /** Name -> value; null keeps the stored value; a missing name is removed. */
  env: Record<string, string | null>;
  enabled: boolean;
}

export type RepoAction = "read" | "comment" | "open_issues" | "push" | "open_prs";
export type RepoMode = "off" | "ask" | "allowed";

/** One set of choices for a repository; null or missing means the next level decides. */
export interface RepoSettings {
  base_branch?: string | null;
  branch_pattern?: string | null;
  commit_style?: string | null;
  pr_draft?: boolean | null;
  labels?: string[] | null;
  reviewers?: string[] | null;
  assignees?: string[] | null;
  actions?: Partial<Record<RepoAction, RepoMode>>;
  ci_fix_attempts?: number | null;
  merge_policy?: "manual" | "low_risk" | null;
  protected_paths?: string[] | null;
  agent_id?: string | null;
  workflow_id?: string | null;
  model_tier?: TierName | null;
  test_command?: string | null;
  lint_command?: string | null;
  pr_template?: boolean | null;
  auto_refresh?: boolean | null;
}

export interface ConnectedRepo {
  repo: string;
  workspace: string | null;
  default_branch: string | null;
  rights: {
    private: boolean;
    read_code: boolean;
    push: boolean;
    read_issues: boolean;
    read_pulls: boolean;
    read_checks: boolean;
  } | null;
  health: {
    checked_at: string;
    error: string | null;
    rate_remaining: number | null;
    token_expires: string | null;
  } | null;
  settings: RepoSettings;
}

export interface Repositories {
  defaults: RepoSettings;
  repos: ConnectedRepo[];
}

export interface IssueRef {
  repo: string;
  number: number;
}

export interface Issue extends IssueRef {
  title: string;
  state: string;
  url: string;
  author: string;
  labels: string[];
  assignees: string[];
  milestone: string | null;
  comments: number;
  updated_at: string;
}

export interface IssuePage {
  issues: Issue[];
  page: number;
  has_more: boolean;
}

export interface IssueDetail extends Issue {
  body: string;
  discussion: { author: string; body: string; created_at: string }[];
  pulls: { number: number; title: string; state: string; url: string }[];
  assigned_to_other: boolean;
  private: boolean;
}

/** An issue as a task's agent saw it. */
export interface AttachedIssue extends IssueRef {
  title: string;
  url: string;
  updated_at: string;
}

export interface FinishOptions {
  close: boolean;
  message: string;
  push: boolean;
  open_pull: boolean;
  comment: string;
  replies?: Record<string, string>;
  per_step?: boolean;
}

/** Everything that would be committed and sent, as the person approves it. */
export interface FinishPlan {
  repo: string;
  head: string;
  base: string;
  message: string;
  files: string[];
  commits: string[];
  /** How many there really are; the lists may be cut. */
  file_count: number;
  commit_count: number | null;
  title: string;
  body: string;
  draft: boolean;
  labels: string[];
  reviewers: string[];
  assignees: string[];
  comment: string;
  replies: [number, string][];
  note: string;
  /** Commits made before the last one: tree, message, files. */
  steps?: [string, string, string[]][];
  push: boolean;
  open_pull: boolean;
  digest: string;
}

export interface FinishState {
  branch: string;
  committed: boolean;
  pushed: boolean;
  url: string | null;
}

export interface PullStatus {
  url: string;
  state: "open" | "merged" | "closed";
  checks: "pending" | "passed" | "failed" | "not_run" | "none";
  review: "approved" | "changes_requested" | "none";
  issue_state: string;
}

export interface IssueClaim {
  comment: string;
  assign: boolean;
  label: string;
}

export interface IssueClaimPlan extends IssueClaim {
  repo: string;
  number: number;
  assignee: string;
  digest: string;
}

export interface ReviewThread {
  id: number;
  path: string;
  line: number | null;
  /** Written by someone who can write to the repository. */
  trusted: boolean;
  resolved?: boolean | null;
  comments: { author: string; body: string }[];
}

export interface BranchUpdate {
  branch: string;
  base: string;
  behind: number;
  unpushed: number;
  conflicts: boolean;
  merging: boolean;
  digest: string;
}

export interface ReviewDraft {
  repo: string;
  number: number;
  sha: string;
  title: string;
  from_fork: boolean;
  body: string;
  left_out: string[];
}

export interface Connections {
  connections: { name: string; kind: string; login: string }[];
  /** "owner/name" in lower case -> the connection it uses. */
  repos: Record<string, string>;
  app: { slug: string; url: string } | null;
}

export interface PullReview {
  url: string;
  threads: ReviewThread[];
  reviews: { author: string; state: string; body: string }[];
}

export interface Planning {
  milestones: { number: number; title: string; open_issues: number }[];
  projects: { number: number; title: string; url: string }[] | null;
}

export interface LabelRule {
  enabled: boolean;
  label: string;
  provider_id: string;
  per_day: number;
  mode?: "start" | "board";
  tokens_per_day?: number;
  progress_comment?: boolean;
}

export interface LabelStatus extends LabelRule {
  started_today: number;
  last: string;
}

export interface GitHubStatus {
  connected: boolean;
  login: string | null;
  token_hint: string | null;
  url?: string;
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
  disks: {
    label: string;
    path: string;
    total: number;
    used: number;
    free: number;
    percent: number;
  }[];
  process: {
    rss: number;
    threads: number;
    cpu_percent: number;
    uptime_s: number;
    children: number;
  };
  active_runs: number;
  sampled_at: string;
}

/* Memory graph (workspace knowledge for agents). */
export type MemoryKind = "goal" | "decision" | "file" | "experience" | "mistake" | "fact";
export type MemoryStatus = "active" | "proposed" | "superseded" | "disputed" | "deleted";
export type MemoryLinkKind =
  | "depends_on"
  | "blocks"
  | "continues"
  | "decided_by"
  | "contradicts"
  | "supersedes"
  | "relates_to";

export interface MemorySource {
  type: "user" | "agent" | "run" | "tool" | "file";
  run_id: string | null;
  agent: string | null;
  ref: string | null;
}

export interface MemoryItem {
  id: string;
  workspace: string;
  kind: MemoryKind;
  title: string;
  body: string;
  paths: string[];
  source: MemorySource;
  confidence: number;
  status: MemoryStatus;
  created_at: string;
  updated_at: string;
  /** A person shared it: every folder of the project sees it. */
  shared?: boolean;
  /** Who was signed in when it was written; empty in local mode. */
  author?: string;
}

export interface MemoryList {
  engine: "python" | "rust";
  items: MemoryItem[];
  proposed: number;
}

export interface MemoryChange {
  id: number;
  item_id: string;
  at: string;
  actor: string;
  action: string;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
}

export interface MemoryLink {
  id: string;
  workspace: string;
  src: string;
  dst: string;
  kind: MemoryLinkKind;
  source: MemorySource;
  created_at: string;
}

export interface MemoryDetail {
  item: MemoryItem;
  history: MemoryChange[];
  links: MemoryLink[];
}

export interface MemoryInput {
  kind: MemoryKind;
  title: string;
  body: string;
  paths: string[];
  confidence: number;
  shared?: boolean;
}

export interface Recalled {
  item: MemoryItem;
  score: number;
  reason: string;
}

export interface MemoryFilters {
  kind?: MemoryKind;
  status?: MemoryStatus;
  q?: string;
}

export type ProjectRole = "viewer" | "member" | "owner";

export type MergePolicy = "manual" | "low_risk";

export type DeployConfig = {
  deploy_command: string;
  rollback_command: string;
  /** The address itself is write-only. */
  has_webhook: boolean;
  auto: boolean;
};

export type Deployment = {
  id: string;
  kind: "deploy" | "rollback";
  status: "pending" | "running" | "succeeded" | "failed" | "rejected";
  repo: string;
  sha: string;
  previous_sha: string;
  command: string;
  webhook: boolean;
  output: string;
  requested_by: string;
  approved_by: string;
  created_at: string;
};

export type Project = {
  id: string;
  name: string;
  role: ProjectRole;
  current: boolean;
  created_at: string;
  share_transcripts?: boolean;
  product_owner_agent_id?: string | null;
  po_instructions?: string;
  po_model_tier?: ModelTier;
  po_ask_level?: AskLevel;
  /** Which provider serves each model tier in this project. */
  tier_providers?: Partial<Record<TierName, string>>;
  /** Changes are done only when these pass. */
  test_command?: string;
  pr_granularity?: PrGranularity;
  /** How often a failing check of a published pull request is fixed; 0: off. */
  ci_fix_attempts?: number;
  /** Who may merge a published change. */
  merge_policy?: MergePolicy;
  protected_paths?: string[];
  lint_command?: string;
  command_rules?: CommandRule[];
};

/** A project's rule for shell commands; only * is special in patterns. */
export type CommandRule = {
  effect: "allow" | "deny";
  pattern: string;
  directory: string;
  network: boolean;
};

/** One action an agent asked for, from the append-only audit log. */
export type AuditEntry = {
  id: number;
  at: string;
  actor: string;
  agent: string;
  run_id: string;
  action: string;
  detail: string;
  decision: string;
  approved_by: string;
  outcome: string;
  duration_ms: number;
};

export type Member = {
  project_id: string;
  user_id: string;
  name: string;
  role: ProjectRole;
};

export type Me = {
  user_id: string;
  name: string;
  is_admin: boolean;
  mode: "local" | "users" | "off";
};

export interface SpecQuestion {
  text: string;
  choices: string[];
}

export interface SpecQuestionRound {
  questions: SpecQuestion[];
  answers: string[];
}

export interface Spec {
  id: string;
  title: string;
  request: string;
  updated_at: string;
  /** What the owner said about prototypes and earlier versions. */
  feedback: string[];
  status: string;
  rounds: SpecQuestionRound[];
  content: string;
  prototype_run_id?: string | null;
  path?: string | null;
  version?: number;
  approved_by?: string | null;
}

export interface IssueWork {
  suggestion: "quick" | "planned";
  reason: string;
  tasks: IssueTask[];
  runs: { id: string; status: string; task: string }[];
  specs: { id: string; title: string; status: string }[];
}

export interface IssueTask {
  id: string;
  title: string;
  status: string;
  run_id: string | null;
}

export interface ProjectTask {
  id: string;
  /** Empty for a task straight from an issue: it has no specification. */
  spec_id: string;
  title: string;
  detail: string;
  status: "todo" | "in_progress" | "done";
  depends_on: string[];
  tier?: ModelTier;
  /** Why the task has that tier. */
  tier_reason?: string;
  run_id: string | null;
  claimed_by?: string | null;
  pr_url?: string | null;
  /** The checks of its pull request, when they are watched. */
  ci?: CiSummary | null;
  /** The task's own git branch, and whether its working copy is still there. */
  branch?: string;
  worktree?: string;
  ready: boolean;
}

export type CiSummary = {
  url: string;
  status: "watching" | "fixing" | "passed" | "handed_over" | "closed";
  outcome: string;
  checks: { name: string; outcome: string; url: string }[];
  detail: string;
  attempts: number;
  fix_run_id: string | null;
};

export interface RetentionRules {
  run_events_days: number | null;
  runs_days: number | null;
  chats_days: number | null;
}

export interface PruneCounts {
  events: number;
  runs: number;
  chats: number;
  chat_messages: number;
}

export interface ImportResult {
  skills: number;
  skills_already_there: number;
  agents: number;
  workflows: number;
  chats: number;
  runs: number;
  settings_replaced: boolean;
}

export type PrGranularity = "task" | "spec";

/** Where a pull request goes. Left out: AgentForge chooses. */
export type PullRequestTarget = { repo?: string; head?: string; base?: string };

export type PullRequestPreview = {
  repo: string;
  head: string;
  base: string;
  title: string;
  body: string;
  digest: string;
  /** The open pull request that would be updated. */
  number: number | null;
  url: string | null;
};

export interface BackupSchedule {
  every_hours: number | null;
  keep: number;
}

export interface BackupState {
  supported: boolean;
  reason: string;
  folder: string;
  schedule: BackupSchedule;
  last: {
    at: string | null;
    ok: boolean | null;
    file: string | null;
    error: string | null;
    last_success_at: string | null;
  };
}

export type EraseScope = "project" | "installation";

export interface ErasePreview {
  scope: EraseScope;
  confirm: string;
  counts: Record<string, number>;
  running: number;
  remains: string[];
}
