import { useEffect, useState } from "react";
import { Check, ShieldCheck } from "lucide-react";
import { api, errorMessage } from "../api/client";
import { LoadError } from "../components/States";
import type { Permissions } from "../api/types";
import { AccountPanel } from "../components/AccountPanel";
import { CommandRulesPanel } from "../components/CommandRulesPanel";
import { PermissionsPicker } from "../components/PermissionsPicker";
import { ModelTiersPanel } from "../components/ModelTiersPanel";
import { ProductOwnerPanel } from "../components/ProductOwnerPanel";
import { ProjectChecksPanel } from "../components/ProjectChecksPanel";
import { ProjectsPanel } from "../components/ProjectsPanel";
import { useResource } from "../hooks/useResource";

/** Defaults that apply to every new task unless the task customizes them. */
export function SettingsView() {
  const stored = useResource(api.getPermissions);
  const [draft, setDraft] = useState<Permissions | null>(null);
  const [status, setStatus] = useState<"idle" | "saving" | "saved">("idle");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (stored.data && draft === null) setDraft(stored.data);
  }, [stored.data, draft]);

  const isDirty = Boolean(
    draft && stored.data && JSON.stringify(draft) !== JSON.stringify(stored.data),
  );

  const save = async () => {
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
    <div className="page">
      <header className="page__header">
        <div>
          <h1 className="page__title">Settings</h1>
          <p className="page__lede">Defaults for every new task. A task can change them for itself.</p>
        </div>
      </header>

      <section className="split" aria-labelledby="perm-title">
        <div className="split__intro">
          <h2 className="panel__title" id="perm-title">
            <ShieldCheck size={16} aria-hidden /> Approvals and access
          </h2>
          <p className="field__hint">
            Ask: each action waits for you. Auto: it runs without asking and still shows in the
            timeline. Off: agents don't get those tools at all.
          </p>
        </div>
        <div className="split__body panel stack">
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
          !stored.error && <p className="working">Loading…</p>
        )}
        {error && (
          <p className="field__error" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions">
          <button
            type="button"
            className="btn btn--primary"
            disabled={!isDirty || status === "saving"}
            onClick={() => void save()}
          >
            {status === "saving" ? "Saving…" : "Save defaults"}
          </button>
          {status === "saved" && !isDirty && (
            <span className="field__hint" role="status">
              <Check size={14} aria-hidden /> Saved. New tasks use these defaults.
            </span>
          )}
        </div>
        </div>
      </section>

      <ProjectsPanel />
      <ProductOwnerPanel />
      <ModelTiersPanel />
      <ProjectChecksPanel />
      <CommandRulesPanel />

      <AccountPanel />
    </div>
  );
}
