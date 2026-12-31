import { useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import { api, errorMessage } from "../api/client";
import { LoadError, LoadingState } from "../components/States";
import type { Permissions } from "../api/types";
import { AccountPanel } from "../components/AccountPanel";
import { BackupPanel } from "../components/BackupPanel";
import { CommandRulesPanel } from "../components/CommandRulesPanel";
import { DataPanel } from "../components/DataPanel";
import { ErasePanel } from "../components/ErasePanel";
import { PausePanel } from "../components/PausePanel";
import { PermissionsPicker } from "../components/PermissionsPicker";
import { ModelTiersPanel } from "../components/ModelTiersPanel";
import { ProductOwnerPanel } from "../components/ProductOwnerPanel";
import { ProjectChecksPanel } from "../components/ProjectChecksPanel";
import { ProjectsPanel } from "../components/ProjectsPanel";
import { SaveRow, type SaveStatus } from "../components/ui/SaveRow";
import { useResource } from "../hooks/useResource";

/** Defaults that apply to every new task unless the task customizes them. */
export function SettingsView() {
  const stored = useResource(api.getPermissions);
  const [draft, setDraft] = useState<Permissions | null>(null);
  const [status, setStatus] = useState<SaveStatus>("idle");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (stored.data && draft === null) setDraft(stored.data);
  }, [stored.data, draft]);

  const isDirty = Boolean(
    draft && stored.data && JSON.stringify(draft) !== JSON.stringify(stored.data),
  );

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!draft) return;
    setStatus("saving");
    setError(null);
    try {
      await api.setPermissions(draft);
      await stored.reload();
      setStatus("saved");
    } catch (err) {
      setError(errorMessage(err));
      setStatus("idle");
    }
  };

  return (
    <div className="page settings">
      <header className="page__header">
        <div>
          <h1 className="page__title">Settings</h1>
          <p className="page__lede">Task defaults, your project and your account.</p>
        </div>
      </header>

      <div className="settings__group">
        <h2 className="section-title">New tasks</h2>
        <section className="split" aria-labelledby="perm-title">
          <div className="split__intro">
            <h3 className="panel__title" id="perm-title">
              <ShieldCheck size={16} aria-hidden /> Approvals and access
            </h3>
            <p className="field__hint">
              These defaults apply to new tasks in this project. A task can have its own settings.
              Continuing a task keeps its saved choices within project limits. Ask waits for
              confirmation. Auto runs eligible actions and records them in the timeline. Off
              removes those tools.
            </p>
            <p className="field__hint">
              Protected files, recorded decisions and interrupted actions with unknown results
              still need review. Manage MCP tools individually in Integrations. A paused task
              may need a model, budget or quota change before it can continue.
            </p>
          </div>
          <form className="split__body panel stack" onSubmit={(event) => void save(event)}>
            {stored.error && !stored.data && (
              <LoadError message={stored.error} onRetry={stored.reload} />
            )}
            {draft ? (
              <PermissionsPicker
                value={draft}
                onChange={(next) => {
                  setDraft(next);
                  setStatus("idle");
                }}
              />
            ) : (
              !stored.error && <LoadingState label="Loading…" />
            )}
            {error && (
              <p dir="auto" className="field__error" role="alert">
                {error}
              </p>
            )}
            <SaveRow
              status={status}
              isDirty={isDirty}
              label="Save defaults"
              savedMessage="Saved. New tasks use these defaults."
            />
          </form>
        </section>
        <PausePanel />
      </div>

      {/* A group with no visible panel (local mode, not the owner) is hidden by CSS. */}
      <div className="settings__group">
        <h2 className="section-title">Project</h2>
        <ProjectsPanel />
        <ProductOwnerPanel />
        <ModelTiersPanel />
        <ProjectChecksPanel />
        <CommandRulesPanel />
      </div>

      <div className="settings__group">
        <h2 className="section-title">Data</h2>
        <DataPanel />
        <BackupPanel />
        <ErasePanel />
      </div>

      <div className="settings__group">
        <h2 className="section-title">Account</h2>
        <AccountPanel />
      </div>
    </div>
  );
}
