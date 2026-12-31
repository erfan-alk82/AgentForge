import { useId, type ReactNode } from "react";
import { api } from "../api/client";
import type { RepoAction, RepoMode } from "../api/types";
import { useResource } from "../hooks/useResource";
import {
  AUTO_REFRESH,
  FIX_ATTEMPTS,
  MERGE_POLICY,
  MODES,
  PR_DRAFT,
  PR_TEMPLATE,
  TIER_OPTIONS,
  type Draft,
  type DraftKey,
} from "../lib/repositories";
import { Select, type SelectOption } from "./ui/Select";

const ACTIONS: readonly [RepoAction, string][] = [
  ["read", "Read"],
  ["comment", "Comment"],
  ["open_issues", "Open issues"],
  ["push", "Push a branch"],
  ["open_prs", "Open pull requests"],
];

type Props = {
  draft: Draft;
  onChange: (draft: Draft) => void;
  /** What an empty field falls back to; shown in it, so nobody has to look it up. */
  inherited: Draft;
  /** What to say where nothing at all is set, by field. */
  fallback?: Partial<Record<DraftKey, string>>;
  problems: Partial<Record<DraftKey, string>>;
};

type FieldProps = {
  id: string;
  label: string;
  hint?: ReactNode;
  error?: string;
  children: (describedBy: string | undefined) => ReactNode;
};

function Field({ id, label, hint, error, children }: FieldProps) {
  const described = [error && `${id}-error`, hint && `${id}-hint`].filter(Boolean).join(" ");
  return (
    <div className="field">
      <label dir="auto" className="field__label" htmlFor={id}>
        {label}
      </label>
      {children(described || undefined)}
      {error && (
        <span dir="auto" className="field__error" id={`${id}-error`} role="alert">
          {error}
        </span>
      )}
      {hint && (
        <span dir="auto" className="field__hint" id={`${id}-hint`}>
          {hint}
        </span>
      )}
    </div>
  );
}

/** A group of settings: its name and purpose beside its fields, stacked where it is narrow. */
export function SettingsGroup({
  title,
  about,
  children,
}: {
  title: string;
  about?: string;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section className="split repo-group" aria-labelledby={id}>
      <div className="split__intro">
        <h3 dir="auto" className="panel__title" id={id}>
          {title}
        </h3>
        {about && <p className="field__hint">{about}</p>}
      </div>
      <div className="split__body repo-fields">{children}</div>
    </section>
  );
}

/** The value picked before its list is there, or after its agent was deleted. */
function withCurrent(options: SelectOption[], value: string, isLoaded: boolean): SelectOption[] {
  if (!value || options.some((option) => option.value === value)) return options;
  return [...options, { value, label: isLoaded ? "No longer available" : "Loading…" }];
}

export function RepoSettingsFields({ draft, onChange, inherited, fallback, problems }: Props) {
  const id = useId();
  const agents = useResource(api.listAgents);
  const workflows = useResource(api.listWorkflows);
  const set = (key: DraftKey, value: string) => onChange({ ...draft, [key]: value });
  const unset = (key: DraftKey) => fallback?.[key] ?? "none";

  const text = (key: DraftKey, label: string, options: { hint?: string; mono?: boolean } = {}) => (
    <Field id={`${id}-${key}`} label={label} hint={options.hint} error={problems[key]}>
      {(describedBy) => (
        <input
          id={`${id}-${key}`}
          className={options.mono ? "input mono" : "input"}
          value={draft[key]}
          placeholder={`Default: ${inherited[key] || unset(key)}`}
          aria-invalid={Boolean(problems[key])}
          aria-describedby={describedBy}
          onChange={(event) => set(key, event.target.value)}
        />
      )}
    </Field>
  );

  const choice = (
    name: string,
    label: string,
    [value, below, whenUnset]: [string, string, string],
    options: SelectOption[],
    onPick: (value: string) => void,
    hint?: string,
  ) => {
    const inheritedLabel = options.find((option) => option.value === below)?.label ?? whenUnset;
    return (
      <Field key={name} id={`${id}-${name}`} label={label} hint={hint}>
        {(describedBy) => (
          <Select
            id={`${id}-${name}`}
            className="input"
            value={value}
            options={[{ value: "", label: `Default: ${inheritedLabel}` }, ...options]}
            aria-describedby={describedBy}
            onChange={onPick}
          />
        )}
      </Field>
    );
  };
  const pick = (
    key: DraftKey,
    label: string,
    options: readonly SelectOption[],
    hint?: string,
    isLoaded = true,
  ) =>
    choice(
      key,
      label,
      [draft[key], inherited[key], unset(key)],
      withCurrent([...options], draft[key], isLoaded),
      (value) => set(key, value),
      hint,
    );

  const setAction = (action: RepoAction, mode: string) => {
    const { [action]: _, ...rest } = draft.actions;
    onChange({ ...draft, actions: mode ? { ...rest, [action]: mode as RepoMode } : rest });
  };
  const title = (draft.commit_style || inherited.commit_style || "{title}").replaceAll(
    "{title}",
    "Add the delete button",
  );

  return (
    <>
      <SettingsGroup
        title="What agents may do"
        about="Pushing to the base branch is never allowed."
      >
        {ACTIONS.map(([action, label]) =>
          choice(
            action,
            label,
            [draft.actions[action] ?? "", inherited.actions[action] ?? "", "Ask first"],
            [...MODES],
            (mode) => setAction(action, mode),
          ),
        )}
      </SettingsGroup>
      <SettingsGroup title="Branches and commits">
        {text("base_branch", "Base branch", { mono: true, hint: "Where pull requests go." })}
        {text("branch_pattern", "Branch name pattern", {
          mono: true,
          hint: "Uses {id}, and may use {slug}.",
        })}
        {text("commit_style", "Commit message style", {
          mono: true,
          hint: `Uses {title}. Example: ${title}`,
        })}
      </SettingsGroup>
      <SettingsGroup title="Pull requests" about="Separate several names with commas.">
        {pick("pr_draft", "Open as", PR_DRAFT)}
        {pick("pr_template", "The repository’s pull request template", PR_TEMPLATE)}
        {text("labels", "Labels")}
        {text("reviewers", "Reviewers")}
        {text("assignees", "Assignees")}
      </SettingsGroup>
      <SettingsGroup
        title="After a pull request"
        about="What happens while its checks run and when they pass."
      >
        {pick("ci_fix_attempts", "Attempts to fix failing checks", FIX_ATTEMPTS)}
        {pick("merge_policy", "Merging", MERGE_POLICY)}
        {text("protected_paths", "Protected paths", {
          mono: true,
          hint: "Never merged without a person.",
        })}
      </SettingsGroup>
      <SettingsGroup title="In the background">
        {pick("auto_refresh", "Check access and health again now and then", AUTO_REFRESH)}
      </SettingsGroup>
      <SettingsGroup
        title="Tasks in its folder"
        about="Used by a task that does not choose its own."
      >
        {pick(
          "agent_id",
          "Agent for a single task",
          (agents.data ?? []).map((agent) => ({ value: agent.id, label: agent.name })),
          undefined,
          Boolean(agents.data),
        )}
        {pick(
          "workflow_id",
          "Workflow for a team",
          (workflows.data ?? []).map((flow) => ({ value: flow.id, label: flow.name })),
          undefined,
          Boolean(workflows.data),
        )}
        {pick("model_tier", "Model tier", TIER_OPTIONS)}
        {text("test_command", "Test command", {
          mono: true,
          hint: "Run before an agent’s work counts as done.",
        })}
        {text("lint_command", "Lint command", { mono: true })}
      </SettingsGroup>
    </>
  );
}
