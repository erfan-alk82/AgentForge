import { useId, useState } from "react";
import { ArrowLeft, RefreshCw } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { ConnectedRepo } from "../api/types";
import { navigate, routeHref } from "../hooks/useHashRoute";
import { useResource } from "../hooks/useResource";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";
import { ImportPlanning } from "./ImportPlanning";
import { LabelStart } from "./LabelStart";
import { ReviewPull } from "./ReviewPull";
import { healthInWords, rightsInWords } from "./Repositories";
import { fromDraft, RepoSettingsFields, toDraft, type Draft } from "./RepoSettingsFields";
import { LoadError, LoadingState } from "./States";
import { Select } from "./ui/Select";

/** One connected repository: what may be done with it, and its rules. */
export function RepositoryPage({ repo }: { repo: string }) {
  const stored = useResource(api.listRepositories);
  const found = stored.data?.repos.find((r) => r.repo.toLowerCase() === repo.toLowerCase());

  return (
    <div className="page page--integrations">
      <header className="page__header">
        <div>
          <a className="field__hint" href={routeHref.integrations}>
            <ArrowLeft size={14} aria-hidden /> Integrations
          </a>
          <h1 className="page__title mono">{found?.repo ?? repo}</h1>
          <p className="page__lede">What agents may do here, and how their work is published.</p>
        </div>
      </header>
      {stored.loading && !stored.data && <LoadingState label="Loading the repository…" />}
      {stored.error && !stored.data && (
        <LoadError message={stored.error} onRetry={() => void stored.reload()} />
      )}
      {stored.data && !found && (
        <div className="empty">
          <h2 className="empty__title">Not connected</h2>
          <p>This project has no repository of that name.</p>
        </div>
      )}
      {found && <Details key={found.repo} link={found} reload={stored.reload} />}
    </div>
  );
}

function Details({ link, reload }: { link: ConnectedRepo; reload: () => Promise<unknown> }) {
  const id = useId();
  const workspaces = useResource(api.listWorkspaces);
  const [draft, setDraft] = useState<Draft>(() => toDraft(link.settings));
  const [workspace, setWorkspace] = useState(link.workspace ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<"check" | "save" | null>(null);

  const run = async (kind: "check" | "save", step: () => Promise<unknown>) => {
    setBusy(kind);
    setError(null);
    try {
      await step();
      await reload();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };
  const save = () =>
    run("save", async () => {
      await api.updateRepository(link.repo, workspace || null, fromDraft(draft));
      toast("Saved");
    });
  const disconnect = async () => {
    const confirmed = await confirmAction({
      message: `Disconnect ${link.repo}? Its settings here are forgotten. Nothing on GitHub or on disk is deleted.`,
      confirmLabel: "Disconnect repository",
      tone: "danger",
    });
    if (!confirmed) return;
    try {
      await api.disconnectRepository(link.repo);
      toast(`Disconnected ${link.repo}`);
      navigate(routeHref.integrations);
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <>
      {error && (
        <div className="notice notice--error" role="alert">
          {error}
        </div>
      )}
      <section className="panel stack" aria-label="Access">
        <h2 className="panel__title">Access</h2>
        <span>{link.rights ? (link.rights.private ? "Private" : "Public") : ""}</span>
        <span className="field__hint">{rightsInWords(link)}</span>
        <span className="field__hint">{healthInWords(link)}</span>
        {link.health?.error && (
          <span className="field__hint" role="status">
            Last check failed: {link.health.error}
          </span>
        )}
        <div className="form-actions">
          <button
            type="button"
            className="btn"
            disabled={busy === "check"}
            aria-busy={busy === "check"}
            onClick={() => void run("check", () => api.checkRepository(link.repo))}
          >
            <RefreshCw size={16} aria-hidden /> Check again
          </button>
          <LabelStart repo={link.repo} />
        </div>
      </section>
      <ReviewPull repo={link.repo} />
      <ImportPlanning repo={link.repo} />
      <form
        className="panel stack"
        aria-label="Settings"
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <h2 className="panel__title">Settings</h2>
        <p className="field__hint">An empty field uses the project default.</p>
        <div className="field">
          <label className="field__label" htmlFor={`${id}-ws`}>
            Folder
          </label>
          <Select
            id={`${id}-ws`}
            className="input"
            value={workspace}
            options={[
              { value: "", label: "Not linked" },
              ...(workspaces.data ?? []).map((w) => ({ value: w.path, label: w.name })),
            ]}
            onChange={setWorkspace}
          />
        </div>
        <RepoSettingsFields draft={draft} onChange={setDraft} inherited="Project default" />
        <div className="form-actions">
          <button
            type="submit"
            className="btn btn--primary"
            disabled={busy === "save"}
            aria-busy={busy === "save"}
          >
            {busy === "save" ? "Saving…" : "Save"}
          </button>
          <button type="button" className="btn btn--danger" onClick={() => void disconnect()}>
            Disconnect
          </button>
        </div>
      </form>
    </>
  );
}
