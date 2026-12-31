import { useId, useRef, useState } from "react";
import { api, errorMessage } from "../../api/client";
import type { ConnectedRepo, RepoSettings } from "../../api/types";
import { useResource } from "../../hooks/useResource";
import { focusProblem } from "../../lib/focusProblem";
import { folderName } from "../../lib/paths";
import { useKeptState } from "../../lib/persist";
import {
  draftProblems,
  fromDraft,
  inheritedDraft,
  isSameDraft,
  PROJECT_FALLBACK,
  toDraft,
  type Draft,
} from "../../lib/repositories";
import { toast } from "../../lib/toast";
import { RepoSettingsFields, SettingsGroup } from "../RepoSettingsFields";
import { Select } from "../ui/Select";

type Edit = { draft: Draft; workspace: string };
type Props = { link: ConnectedRepo; defaults: RepoSettings; reload: () => Promise<unknown> };

/** This repository's own rules. Edits are kept when the person leaves the page and comes back. */
export function RepoSettingsForm({ link, defaults, reload }: Props) {
  const id = useId();
  const formRef = useRef<HTMLFormElement>(null);
  const stateRef = useRef<HTMLParagraphElement>(null);
  const workspaces = useResource(api.listWorkspaces);
  const [edit, setEdit] = useKeptState<Edit | null>(`repo-settings.${link.repo}`, null);
  const [wasSubmitted, setSubmitted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setSaving] = useState(false);

  const stored: Edit = { draft: toDraft(link.settings), workspace: link.workspace ?? "" };
  const { draft, workspace } = edit ?? stored;
  const isDirty = !isSameDraft(draft, stored.draft) || workspace !== stored.workspace;
  const problems = draftProblems(draft);

  const folders = (workspaces.data ?? []).map((w) => ({ value: w.path, label: w.name }));
  const isListed = !workspace || folders.some((folder) => folder.value === workspace);

  const reset = () => {
    setEdit(null);
    setSubmitted(false);
    setError(null);
  };
  const save = async () => {
    setSubmitted(true);
    if (Object.keys(problems).length > 0) {
      focusProblem(formRef.current);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await api.updateRepository(link.repo, workspace || null, fromDraft(draft));
      await reload();
      reset();
      // Save is switched off now; what it said takes the keyboard instead.
      stateRef.current?.focus();
      toast("Repository settings saved");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form
      ref={formRef}
      className="panel repo-settings"
      aria-labelledby={`${id}-title`}
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <header className="repo-settings__head">
        <h2 className="panel__title" id={`${id}-title`}>
          Settings
        </h2>
        <p className="field__hint">
          What you leave empty follows the project defaults, shown in each field.
        </p>
      </header>
      <SettingsGroup title="Folder" about="Where agents work on this repository.">
        <div className="field">
          <label className="field__label" htmlFor={`${id}-ws`}>
            Linked folder
          </label>
          <Select
            id={`${id}-ws`}
            className="input"
            value={workspace}
            options={[
              { value: "", label: "Not linked" },
              ...folders,
              // A forgotten workspace stays visible, so saving does not quietly unlink it.
              ...(isListed ? [] : [{ value: workspace, label: folderName(workspace) }]),
            ]}
            aria-describedby={workspace ? `${id}-path` : undefined}
            onChange={(path) => setEdit({ draft, workspace: path })}
          />
          {workspace && (
            <span className="field__hint mono repo-settings__path" id={`${id}-path`}>
              {workspace}
            </span>
          )}
        </div>
      </SettingsGroup>
      <RepoSettingsFields
        draft={draft}
        onChange={(next) => setEdit({ draft: next, workspace })}
        inherited={inheritedDraft(defaults)}
        fallback={{
          ...PROJECT_FALLBACK,
          base_branch: link.default_branch ?? PROJECT_FALLBACK.base_branch,
        }}
        problems={wasSubmitted ? problems : {}}
      />
      <div className="repo-settings__save" data-dirty={isDirty}>
        <p ref={stateRef} className="repo-settings__state" role="status" tabIndex={-1}>
          {isDirty ? "Unsaved changes" : "All changes saved"}
        </p>
        {error && (
          <p dir="auto" className="field__error" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions">
          {isDirty && (
            <button type="button" className="btn btn--ghost" disabled={isSaving} onClick={reset}>
              Discard changes
            </button>
          )}
          <button
            type="submit"
            className="btn btn--primary"
            disabled={!isDirty || isSaving}
            aria-busy={isSaving}
          >
            {isSaving ? "Saving…" : "Save settings"}
          </button>
        </div>
      </div>
    </form>
  );
}
