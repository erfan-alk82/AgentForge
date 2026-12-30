/** Connected repositories in words, and the form behind their settings. */
import type { ConnectedRepo, RepoAction, RepoMode, RepoSettings } from "../api/types";
import { TIERS } from "./tiers";

type RightKey = Exclude<keyof NonNullable<ConnectedRepo["rights"]>, "private">;

/** What the token may do, and what does not work without it. */
export const RIGHTS: readonly { key: RightKey; label: string; without: string }[] = [
  { key: "read_code", label: "Read code", without: "agents can’t read or clone it" },
  { key: "push", label: "Push branches", without: "finished work can’t be pushed" },
  { key: "read_issues", label: "Issues", without: "its issues can’t be listed" },
  { key: "read_pulls", label: "Pull requests", without: "reviews can’t be read" },
  { key: "read_checks", label: "Checks", without: "failing checks can’t be seen or fixed" },
];

export function missingRights(repo: ConnectedRepo) {
  const { rights } = repo;
  return rights ? RIGHTS.filter((right) => !rights[right.key]) : [];
}

/** One badge for the overview: whether work in this repository can go through. */
export function repoState(repo: ConnectedRepo): { label: string; tone?: string } {
  if (repo.health?.error) return { label: "Last check failed", tone: "failed" };
  if (!repo.rights) return { label: "Not checked yet" };
  if (!repo.rights.read_code) return { label: "No access", tone: "failed" };
  if (missingRights(repo).length > 0) return { label: "Rights missing", tone: "awaiting_approval" };
  return { label: "Ready", tone: "completed" };
}

/** The dates of all checks speak about the same token; the newest one counts. */
export function tokenExpiry(repos: readonly ConnectedRepo[]): string | null {
  const [newest] = repos
    .flatMap((repo) => (repo.health ? [repo.health] : []))
    .sort((a, b) => b.checked_at.localeCompare(a.checked_at));
  return newest?.token_expires ?? null;
}

const DAY = 86_400_000;

/** GitHub writes "2027-02-01 00:00:00 UTC". Unreadable dates are shown as they came. */
export function expiryInWords(
  expires: string,
  now: number = Date.now(),
): { text: string; isSoon: boolean } {
  const at = Date.parse(expires.replace(/^(\S+) (\S+) UTC$/, "$1T$2Z"));
  if (Number.isNaN(at)) return { text: `Token expires ${expires}`, isSoon: false };
  const date = new Date(at).toLocaleDateString();
  const days = Math.ceil((at - now) / DAY);
  if (days <= 0) return { text: `Token expired on ${date}`, isSoon: true };
  if (days <= 14)
    return { text: `Token expires in ${days} ${days === 1 ? "day" : "days"}`, isSoon: true };
  return { text: `Token expires on ${date}`, isSoon: false };
}

export const REPO_NAME = /^[\w.-]+\/[\w.-]+$/;

/** Accepts what people paste: the address of the page or of the clone. */
export function repoName(text: string): string {
  const path = text.trim().replace(/^(?:https?:\/\/[^/]+\/|git@[^:]+:)/, "");
  return path.replace(/\/+$/, "").replace(/\.git$/, "");
}

/* ---- Settings ------------------------------------------------------------------ */

/** The form's own shape: lists as text, "" for "not said here". */
export type Draft = Record<
  | "base_branch"
  | "branch_pattern"
  | "commit_style"
  | "pr_draft"
  | "labels"
  | "reviewers"
  | "assignees"
  | "ci_fix_attempts"
  | "merge_policy"
  | "protected_paths"
  | "agent_id"
  | "workflow_id"
  | "model_tier"
  | "test_command"
  | "lint_command"
  | "pr_template"
  | "auto_refresh",
  string
> & { actions: Partial<Record<RepoAction, RepoMode>> };

export type DraftKey = Exclude<keyof Draft, "actions">;

const list = (items?: string[] | null) => (items ?? []).join(", ");
const items = (text: string) => {
  const found = text
    .split(/[,\n]/)
    .map((s) => s.trim())
    .filter(Boolean);
  return found.length ? found : null;
};
const flag = (value?: boolean | null) => (value == null ? "" : String(value));

export function toDraft(settings: RepoSettings): Draft {
  return {
    base_branch: settings.base_branch ?? "",
    branch_pattern: settings.branch_pattern ?? "",
    commit_style: settings.commit_style ?? "",
    pr_draft: flag(settings.pr_draft),
    labels: list(settings.labels),
    reviewers: list(settings.reviewers),
    assignees: list(settings.assignees),
    ci_fix_attempts: settings.ci_fix_attempts == null ? "" : String(settings.ci_fix_attempts),
    merge_policy: settings.merge_policy ?? "",
    protected_paths: list(settings.protected_paths),
    agent_id: settings.agent_id ?? "",
    workflow_id: settings.workflow_id ?? "",
    model_tier: settings.model_tier ?? "",
    test_command: settings.test_command ?? "",
    lint_command: settings.lint_command ?? "",
    pr_template: flag(settings.pr_template),
    auto_refresh: flag(settings.auto_refresh),
    actions: settings.actions ?? {},
  };
}

export function fromDraft(draft: Draft): RepoSettings {
  return {
    base_branch: draft.base_branch.trim() || null,
    branch_pattern: draft.branch_pattern.trim() || null,
    commit_style: draft.commit_style.trim() || null,
    pr_draft: draft.pr_draft === "" ? null : draft.pr_draft === "true",
    labels: items(draft.labels),
    reviewers: items(draft.reviewers),
    assignees: items(draft.assignees),
    ci_fix_attempts: draft.ci_fix_attempts === "" ? null : Number(draft.ci_fix_attempts),
    merge_policy: (draft.merge_policy || null) as RepoSettings["merge_policy"],
    protected_paths: items(draft.protected_paths),
    agent_id: draft.agent_id || null,
    workflow_id: draft.workflow_id || null,
    model_tier: (draft.model_tier || null) as RepoSettings["model_tier"],
    test_command: draft.test_command.trim() || null,
    lint_command: draft.lint_command.trim() || null,
    pr_template: draft.pr_template === "" ? null : draft.pr_template === "true",
    auto_refresh: draft.auto_refresh === "" ? null : draft.auto_refresh === "true",
    actions: draft.actions,
  };
}

const BRANCH = /^(?!-)(?!.*\.\.)[A-Za-z0-9._/-]{1,200}(?<![./])$/;

/** What the server would refuse, said at the field before it is sent. */
export function draftProblems(draft: Draft): Partial<Record<DraftKey, string>> {
  const { base_branch, branch_pattern, commit_style } = fromDraft(draft);
  const sample = branch_pattern?.replaceAll("{slug}", "a").replaceAll("{id}", "1") ?? "";
  return {
    ...(base_branch && !BRANCH.test(base_branch)
      ? { base_branch: "That is not a valid branch name." }
      : {}),
    ...(branch_pattern && (!branch_pattern.includes("{id}") || !BRANCH.test(sample))
      ? { branch_pattern: "Use a branch name that contains {id}, such as agents/{slug}-{id}." }
      : {}),
    ...(commit_style && !commit_style.includes("{title}")
      ? { commit_style: "Include {title}, such as feat: {title}." }
      : {}),
  };
}

export const PR_DRAFT = [
  { value: "true", label: "Draft" },
  { value: "false", label: "Ready for review" },
] as const;
export const PR_TEMPLATE = [
  { value: "true", label: "Follow it" },
  { value: "false", label: "Ignore it" },
] as const;
export const AUTO_REFRESH = [
  { value: "true", label: "Yes" },
  { value: "false", label: "No" },
] as const;
export const MERGE_POLICY = [
  { value: "manual", label: "A person merges" },
  { value: "low_risk", label: "Merge low-risk changes after checks pass" },
] as const;
export const MODES = [
  { value: "off", label: "Off" },
  { value: "ask", label: "Ask first" },
  { value: "allowed", label: "Allowed without asking" },
] as const;
export const FIX_ATTEMPTS = ["0", "1", "2", "3", "4", "5"].map((value) => ({
  value,
  label: value === "0" ? "Don’t fix them" : value,
}));
export const TIER_OPTIONS = TIERS.map((tier) => ({ value: tier.value, label: tier.label }));

/** What applies where neither the repository nor the project says anything. */
export const BUILT_IN: Draft = {
  ...toDraft({} as RepoSettings),
  branch_pattern: "agentforge/{slug}-{id}",
  commit_style: "{title}",
  pr_draft: "false",
  pr_template: "false",
  auto_refresh: "true",
  actions: {
    read: "allowed",
    comment: "ask",
    open_issues: "ask",
    push: "ask",
    open_prs: "ask",
  },
};

/** Words for fields where nothing is set anywhere. */
export const PROJECT_FALLBACK: Partial<Record<DraftKey, string>> = {
  base_branch: "the repository’s default branch",
  ci_fix_attempts: "as in Settings",
  merge_policy: "as in Settings",
  protected_paths: "as in Settings",
  test_command: "as in Settings",
  lint_command: "as in Settings",
};

/** What a repository falls back to: the project's choices over the built-in ones. */
export function inheritedDraft(defaults: RepoSettings): Draft {
  const project = toDraft(defaults);
  const keys = Object.keys(BUILT_IN).filter((key): key is DraftKey => key !== "actions");
  const merged = Object.fromEntries(keys.map((key) => [key, project[key] || BUILT_IN[key]]));
  return { ...BUILT_IN, ...merged, actions: { ...BUILT_IN.actions, ...project.actions } };
}

/** Compares what would be stored, so a stray space or the order of a list's keys is no change. */
export function isSameDraft(a: Draft, b: Draft): boolean {
  const stored = (draft: Draft) => {
    const { actions, ...rest } = fromDraft(draft);
    return JSON.stringify([rest, Object.entries(actions ?? {}).sort()]);
  };
  return stored(a) === stored(b);
}
