import { useId, useState } from "react";
import { FolderGit2, Plus } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { ConnectedRepo, RepoSettings } from "../api/types";
import { routeHref } from "../hooks/useHashRoute";
import { useResource } from "../hooks/useResource";
import { toast } from "../lib/toast";
import { Drawer } from "./Drawer";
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

export function rightsInWords({ rights }: ConnectedRepo): string {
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

export function healthInWords({ health }: ConnectedRepo): string {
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
  const [editing, setEditing] = useState(false);

  const saved = async (message: string) => {
    setAdding(false);
    setEditing(false);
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
      {stored.data?.repos.length === 0 && (
        <p className="field__hint">
          None connected. Agents then go by each folder&rsquo;s Git remote.
        </p>
      )}
      <ul className="tool-list">
        {stored.data?.repos.map((repo) => (
          <li key={repo.repo} className="stack">
            <a className="mono" href={routeHref.repository(repo.repo)}>
              {repo.repo}
              {repo.rights && ` (${repo.rights.private ? "private" : "public"})`}
            </a>
            <span className="field__hint">{rightsInWords(repo)}</span>
          </li>
        ))}
      </ul>
      {stored.data && (
        <div className="form-actions">
          <button type="button" className="btn btn--primary" onClick={() => setAdding(true)}>
            <Plus size={16} aria-hidden /> Connect repository
          </button>
          <button type="button" className="btn" onClick={() => setEditing(true)}>
            Project defaults
          </button>
        </div>
      )}
      {adding && <ConnectDrawer onClose={() => setAdding(false)} onDone={saved} />}
      {editing && stored.data && (
        <DefaultsDrawer
          settings={stored.data.defaults}
          onClose={() => setEditing(false)}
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

function DefaultsDrawer({ settings, onClose, onDone }: DrawerProps & { settings: RepoSettings }) {
  const [draft, setDraft] = useState<Draft>(() => toDraft(settings));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.setRepositoryDefaults(fromDraft(draft));
      await onDone("Saved");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Drawer
      isOpen
      size="lg"
      title="Project defaults"
      description="Used by every repository that does not say otherwise."
      onClose={onClose}
      onSubmit={() => void save()}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn btn--primary" disabled={busy} aria-busy={busy}>
            {busy ? "Saving…" : "Save"}
          </button>
        </>
      }
    >
      <RepoSettingsFields draft={draft} onChange={setDraft} inherited="AgentForge default" />
      {error && (
        <div className="notice notice--error" role="alert">
          {error}
        </div>
      )}
    </Drawer>
  );
}
