import { useId, useState } from "react";
import { FolderGit2, Plus, RefreshCw, SlidersHorizontal } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { ConnectedRepo, Repositories as Stored, RepoSettings } from "../api/types";
import { useResource } from "../hooks/useResource";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";
import { Drawer } from "./Drawer";
import { LabelStart } from "./LabelStart";
import { fromDraft, RepoSettingsFields, toDraft, type Draft } from "./RepoSettingsFields";
import { LoadError, LoadingState } from "./States";
import { Select } from "./ui/Select";

const CLONE = "__clone__";

const RIGHTS: [keyof NonNullable<ConnectedRepo["rights"]>, string][] = [
  ["read_code", "read code"],
  ["push", "push"],
  ["read_issues", "issues"],
  ["read_pulls", "pull requests"],
  ["read_checks", "checks"],
];

function rightsInWords({ rights }: ConnectedRepo): string {
  if (!rights) return "Rights not checked yet.";
  const can = RIGHTS.filter(([key]) => rights[key]).map(([, word]) => word);
  const missing = RIGHTS.filter(([key]) => !rights[key]).map(([, word]) => word);
  return [
    can.length ? `Can use: ${can.join(", ")}.` : "No access.",
    missing.length ? `Missing permission: ${missing.join(", ")}.` : "",
  ]
    .join(" ")
    .trim();
}

function healthInWords({ health }: ConnectedRepo): string {
  if (!health) return "";
  const parts = [`Checked ${new Date(health.checked_at).toLocaleString()}`];
  if (health.rate_remaining !== null) parts.push(`${health.rate_remaining} requests left`);
  if (health.token_expires) parts.push(`token expires ${health.token_expires}`);
  return parts.join(" · ");
}

/** The repositories this project works with, and the rules each one gives agents. */
export function Repositories() {
  const id = useId();
  const stored = useResource(api.listRepositories);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<ConnectedRepo | "defaults" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState<string | null>(null);

  const check = async (repo: string) => {
    setChecking(repo);
    setError(null);
    try {
      await api.checkRepository(repo);
      await stored.reload();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setChecking(null);
    }
  };
  const saved = async (message: string) => {
    setAdding(false);
    setEditing(null);
    toast(message);
    await stored.reload();
  };

  return (
    <section className="panel stack" aria-labelledby={`${id}-title`}>
      <div className="integration__head">
        <FolderGit2 size={22} aria-hidden />
        <h2 className="panel__title integration__title" id={`${id}-title`}>
          Repositories
        </h2>
      </div>
      <p className="page__lede">The GitHub repositories this project works with.</p>
      {stored.loading && !stored.data && <LoadingState label="Loading repositories" />}
      {stored.error && !stored.data && (
        <LoadError message={stored.error} onRetry={() => void stored.reload()} />
      )}
      {error && (
        <div className="notice notice--error" role="alert">
          {error}
        </div>
      )}
      {stored.data?.repos.length === 0 && (
        <p className="field__hint">
          None connected. Agents then go by each folder&rsquo;s Git remote.
        </p>
      )}
      <ul className="tool-list">
        {stored.data?.repos.map((repo) => (
          <li key={repo.repo} className="stack">
            <span className="mono">
              {repo.repo}
              {repo.rights && ` (${repo.rights.private ? "private" : "public"})`}
            </span>
            <span className="field__hint">{repo.workspace ?? "No folder linked."}</span>
            <span className="field__hint">{rightsInWords(repo)}</span>
            <span className="field__hint">{healthInWords(repo)}</span>
            {repo.health?.error && (
              <span className="field__hint" role="status">
                Last check failed: {repo.health.error}
              </span>
            )}
            <div className="form-actions">
              <button type="button" className="btn" onClick={() => setEditing(repo)}>
                <SlidersHorizontal size={16} aria-hidden /> Settings
              </button>
              <button
                type="button"
                className="btn"
                disabled={checking === repo.repo}
                aria-busy={checking === repo.repo}
                onClick={() => void check(repo.repo)}
              >
                <RefreshCw size={16} aria-hidden /> Check again
              </button>
              <LabelStart repo={repo.repo} />
            </div>
          </li>
        ))}
      </ul>
      {stored.data && (
        <div className="form-actions">
          <button type="button" className="btn btn--primary" onClick={() => setAdding(true)}>
            <Plus size={16} aria-hidden /> Connect repository
          </button>
          <button type="button" className="btn" onClick={() => setEditing("defaults")}>
            Project defaults
          </button>
        </div>
      )}
      {adding && <ConnectDrawer onClose={() => setAdding(false)} onDone={saved} />}
      {editing && stored.data && (
        <SettingsDrawer
          repo={editing}
          stored={stored.data}
          onClose={() => setEditing(null)}
          onDone={saved}
        />
      )}
    </section>
  );
}

type DrawerProps = { onClose: () => void; onDone: (message: string) => Promise<void> };

function ConnectDrawer({ onClose, onDone }: DrawerProps) {
  const id = useId();
  const available = useResource(api.availableRepositories);
  const workspaces = useResource(api.listWorkspaces);
  const [repo, setRepo] = useState("");
  const [workspace, setWorkspace] = useState("");
  const [parent, setParent] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const suggest = async (name: string) => {
    if (!/^[\w.-]+\/[\w.-]+$/.test(name)) return;
    try {
      const found = await api.suggestedWorkspace(name);
      if (found) setWorkspace(found);
    } catch {
      // Only a suggestion: the person can still pick the folder.
    }
  };
  const connect = async () => {
    const name = repo.trim();
    if (!/^[\w.-]+\/[\w.-]+$/.test(name)) {
      setError("Enter a repository as owner/name.");
      return;
    }
    if (workspace === CLONE && !parent.trim()) {
      setError("Enter the folder to clone into.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      let path: string | null = workspace || null;
      if (workspace === CLONE) {
        path = (await api.cloneWorkspace({ repo: name, parent: parent.trim() })).path;
        setWorkspace(path);
      }
      await api.connectRepository(name, path);
      await onDone(`Connected ${name}`);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Drawer
      isOpen
      title="Connect a repository"
      onClose={onClose}
      onSubmit={() => void connect()}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn btn--primary" disabled={busy} aria-busy={busy}>
            {busy ? "Connecting…" : "Connect"}
          </button>
        </>
      }
    >
      <div className="field">
        <label className="field__label" htmlFor={`${id}-repo`}>
          Repository
        </label>
        <input
          id={`${id}-repo`}
          className="input mono"
          list={`${id}-repos`}
          value={repo}
          placeholder="owner/name"
          onChange={(e) => {
            setRepo(e.target.value);
            void suggest(e.target.value.trim());
          }}
        />
        <datalist id={`${id}-repos`}>
          {available.data?.map((r) => (
            <option key={r.repo} value={r.repo}>
              {r.private ? "private" : "public"}
            </option>
          ))}
        </datalist>
        <span className="field__hint">
          {available.loading && !available.data
            ? "Loading your repositories…"
            : "Type to search those your account can reach."}
        </span>
      </div>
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
            { value: CLONE, label: "Clone it into a new folder…" },
          ]}
          onChange={setWorkspace}
        />
      </div>
      {workspace === CLONE && (
        <div className="field">
          <label className="field__label" htmlFor={`${id}-parent`}>
            Clone inside
          </label>
          <input
            id={`${id}-parent`}
            className="input mono"
            value={parent}
            onChange={(e) => setParent(e.target.value)}
          />
        </div>
      )}
      {error && (
        <div className="notice notice--error" role="alert">
          {error}
        </div>
      )}
    </Drawer>
  );
}

function SettingsDrawer({
  repo,
  stored,
  onClose,
  onDone,
}: DrawerProps & { repo: ConnectedRepo | "defaults"; stored: Stored }) {
  const isDefaults = repo === "defaults";
  const settings: RepoSettings = isDefaults ? stored.defaults : repo.settings;
  const [draft, setDraft] = useState<Draft>(() => toDraft(settings));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const run = async (step: () => Promise<unknown>, message: string) => {
    setBusy(true);
    setError(null);
    try {
      await step();
      await onDone(message);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const save = () =>
    run(
      () =>
        isDefaults
          ? api.setRepositoryDefaults(fromDraft(draft))
          : api.updateRepository(repo.repo, repo.workspace, fromDraft(draft)),
      "Saved",
    );
  const disconnect = async () => {
    if (isDefaults) return;
    const confirmed = await confirmAction({
      message: `Disconnect ${repo.repo}? Its settings here are forgotten. Nothing on GitHub or on disk is deleted.`,
      confirmLabel: "Disconnect repository",
      tone: "danger",
    });
    if (confirmed) {
      await run(() => api.disconnectRepository(repo.repo), `Disconnected ${repo.repo}`);
    }
  };

  return (
    <Drawer
      isOpen
      size="lg"
      title={isDefaults ? "Project defaults" : repo.repo}
      description={
        isDefaults
          ? "Used by every repository that does not say otherwise."
          : "An empty field uses the project default."
      }
      onClose={onClose}
      onSubmit={() => void save()}
      footer={
        <>
          {!isDefaults && (
            <button type="button" className="btn btn--danger" onClick={() => void disconnect()}>
              Disconnect
            </button>
          )}
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn btn--primary" disabled={busy} aria-busy={busy}>
            {busy ? "Saving…" : "Save"}
          </button>
        </>
      }
    >
      <RepoSettingsFields
        draft={draft}
        onChange={setDraft}
        inherited={isDefaults ? "AgentForge default" : "Project default"}
      />
      {error && (
        <div className="notice notice--error" role="alert">
          {error}
        </div>
      )}
    </Drawer>
  );
}
