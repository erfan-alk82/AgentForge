import { useId } from "react";
import { api } from "../api/client";
import type { RepoAction, RepoMode, RepoSettings } from "../api/types";
import { useResource } from "../hooks/useResource";
import { TIERS } from "../lib/tiers";
import { Select } from "./ui/Select";

const ACTIONS: [RepoAction, string][] = [
  ["read", "Read"],
  ["comment", "Comment"],
  ["open_issues", "Open issues"],
  ["push", "Push a branch"],
  ["open_prs", "Open pull requests"],
];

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

const list = (items?: string[] | null) => (items ?? []).join(", ");
const items = (text: string) => {
  const found = text
    .split(/[,\n]/)
    .map((s) => s.trim())
    .filter(Boolean);
  return found.length ? found : null;
};

export function toDraft(settings: RepoSettings): Draft {
  return {
    base_branch: settings.base_branch ?? "",
    branch_pattern: settings.branch_pattern ?? "",
    commit_style: settings.commit_style ?? "",
    pr_draft: settings.pr_draft == null ? "" : String(settings.pr_draft),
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
    pr_template: settings.pr_template == null ? "" : String(settings.pr_template),
    auto_refresh: settings.auto_refresh == null ? "" : String(settings.auto_refresh),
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

type Props = {
  draft: Draft;
  onChange: (draft: Draft) => void;
  /** What an empty field falls back to: "project default" or "AgentForge's". */
  inherited: string;
};

export function RepoSettingsFields({ draft, onChange, inherited }: Props) {
  const id = useId();
  const agents = useResource(api.listAgents);
  const workflows = useResource(api.listWorkflows);
  const set = (key: keyof Draft, value: Draft[keyof Draft]) => onChange({ ...draft, [key]: value });
  const text = (key: Exclude<keyof Draft, "actions">, label: string, hint?: string) => (
    <div className="field">
      <label className="field__label" htmlFor={`${id}-${key}`}>
        {label}
      </label>
      <input
        id={`${id}-${key}`}
        className="input"
        value={draft[key]}
        placeholder={inherited}
        onChange={(e) => set(key, e.target.value)}
      />
      {hint && <span className="field__hint">{hint}</span>}
    </div>
  );
  const select = (
    name: string,
    label: string,
    value: string,
    options: [string, string][],
    onPick: (value: string) => void,
  ) => (
    <div className="field" key={name}>
      <label className="field__label" htmlFor={`${id}-${name}`}>
        {label}
      </label>
      <Select
        id={`${id}-${name}`}
        className="input"
        value={value}
        options={[
          { value: "", label: inherited },
          ...options.map(([option, shown]) => ({ value: option, label: shown })),
        ]}
        onChange={onPick}
      />
    </div>
  );
  const example = (draft.commit_style || "{title}").replace("{title}", "Add the delete button");

  return (
    <>
      <h3 className="section-title">Branches and commits</h3>
      {text("base_branch", "Base branch")}
      {text("branch_pattern", "Branch name pattern", "Uses {id}, and may use {slug}.")}
      {text("commit_style", "Commit message style", `Uses {title}. Example: ${example}`)}
      <h3 className="section-title">Pull requests</h3>
      {select(
        "pr_draft",
        "Open as",
        draft.pr_draft,
        [
          ["true", "Draft"],
          ["false", "Ready for review"],
        ],
        (value) => set("pr_draft", value),
      )}
      {text("labels", "Labels", "Separate several with commas.")}
      {text("reviewers", "Reviewers")}
      {text("assignees", "Assignees")}
      {select(
        "pr_template",
        "The repository’s pull request template",
        draft.pr_template,
        [
          ["true", "Follow it"],
          ["false", "Ignore it"],
        ],
        (value) => set("pr_template", value),
      )}
      <h3 className="section-title">Tasks in its folder</h3>
      {select(
        "agent_id",
        "Agent for a single task",
        draft.agent_id,
        (Array.isArray(agents.data) ? agents.data : []).map((a) => [a.id, a.name]),
        (value) => set("agent_id", value),
      )}
      {select(
        "workflow_id",
        "Workflow for a team",
        draft.workflow_id,
        (Array.isArray(workflows.data) ? workflows.data : []).map((w) => [w.id, w.name]),
        (value) => set("workflow_id", value),
      )}
      {select(
        "model_tier",
        "Model tier",
        draft.model_tier,
        TIERS.map((t) => [t.value, t.label]),
        (value) => set("model_tier", value),
      )}
      {text("test_command", "Test command", "Run before an agent’s work counts as done.")}
      {text("lint_command", "Lint command")}
      <h3 className="section-title">Background</h3>
      {select(
        "auto_refresh",
        "Check access and health again now and then",
        draft.auto_refresh,
        [
          ["true", "Yes"],
          ["false", "No"],
        ],
        (value) => set("auto_refresh", value),
      )}
      <h3 className="section-title">What agents may do</h3>
      {ACTIONS.map(([action, label]) =>
        select(
          action,
          label,
          draft.actions[action] ?? "",
          [
            ["off", "Off"],
            ["ask", "Ask first"],
            ["allowed", "Allowed without asking"],
          ],
          (value) => {
            const actions = { ...draft.actions };
            if (value) actions[action] = value as RepoMode;
            else delete actions[action];
            set("actions", actions);
          },
        ),
      )}
      <p className="field__hint">Pushing to the base branch is never allowed.</p>
      <h3 className="section-title">After a pull request</h3>
      {text("ci_fix_attempts", "CI fix attempts", "0 to 5.")}
      {select(
        "merge_policy",
        "Merge policy",
        draft.merge_policy,
        [
          ["manual", "A person merges"],
          ["low_risk", "Merge low-risk changes after checks pass"],
        ],
        (value) => set("merge_policy", value),
      )}
      {text("protected_paths", "Protected paths", "Never merged without a person.")}
    </>
  );
}
