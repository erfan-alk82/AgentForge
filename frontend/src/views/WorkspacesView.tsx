import { useState, type FormEvent } from "react";
import { Check, Folder, FolderPlus, Pencil, Trash2, X, XCircle } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Workspace } from "../api/types";
import { FolderBrowser } from "../components/FolderBrowser";
import type { Resource } from "../hooks/useResource";
import { relativeTime } from "../lib/format";

type Props = { workspaces: Resource<Workspace[]>; roots: readonly string[] };

export function WorkspacesView({ workspaces, roots }: Props) {
  const [isBrowsing, setBrowsing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const list = workspaces.data ?? [];

  const add = async (path: string, name: string, create: boolean) => {
    await api.createWorkspace({ name, path, create_folder: create });
    setBrowsing(false);
    await workspaces.reload();
  };

  const act = async (action: () => Promise<unknown>) => {
    setError(null);
    try {
      await action();
      await workspaces.reload();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <div className="page">
      <header className="page__header">
        <div>
          <h1 className="page__title">Workspaces</h1>
          <p className="page__lede">
            Folders the agent may work in. Each run is confined to one of them.
            {roots.length > 0 && (
              <>
                {" "}
                Allowed location: <span className="mono">{roots.join(", ")}</span>
              </>
            )}
          </p>
        </div>
        <button type="button" className="btn btn--primary" onClick={() => setBrowsing(true)}>
          <FolderPlus size={16} aria-hidden /> Add folder
        </button>
      </header>

      {error && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> {error}
        </div>
      )}
      {workspaces.error && !workspaces.data && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> {workspaces.error}
        </div>
      )}
      {workspaces.loading && !workspaces.data && <p className="working">Loading workspaces…</p>}

      {list.length > 0 && (
        <ul className="provider-list">
          {list.map((workspace) => (
            <WorkspaceRow
              key={workspace.id}
              workspace={workspace}
              onRename={(name) => act(() => api.renameWorkspace(workspace.id, name))}
              onForget={() => {
                const question = `Forget “${workspace.name}”? The folder and its files stay on disk.`;
                if (window.confirm(question)) void act(() => api.deleteWorkspace(workspace.id));
              }}
            />
          ))}
        </ul>
      )}

      <FolderBrowser isOpen={isBrowsing} onClose={() => setBrowsing(false)} onPick={add} />
    </div>
  );
}

type RowProps = {
  workspace: Workspace;
  onRename: (name: string) => Promise<void>;
  onForget: () => void;
};

function WorkspaceRow({ workspace, onRename, onForget }: RowProps) {
  const [isEditing, setEditing] = useState(false);
  const [name, setName] = useState(workspace.name);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) return;
    await onRename(name.trim());
    setEditing(false);
  };

  const used = workspace.last_used_at ? `used ${relativeTime(workspace.last_used_at)}` : "never used";

  return (
    <li className="provider-row">
      {isEditing ? (
        <form className="inline-edit" onSubmit={save}>
          <label className="visually-hidden" htmlFor={`ws-${workspace.id}`}>
            Workspace name
          </label>
          <input
            id={`ws-${workspace.id}`}
            className="input"
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={80}
            autoFocus
          />
          <button type="submit" className="icon-btn" aria-label="Save name">
            <Check size={16} aria-hidden />
          </button>
          <button
            type="button"
            className="icon-btn"
            aria-label="Cancel renaming"
            onClick={() => {
              setName(workspace.name);
              setEditing(false);
            }}
          >
            <X size={16} aria-hidden />
          </button>
        </form>
      ) : (
        <div>
          <div className="provider-row__name">
            <Folder size={14} aria-hidden /> {workspace.name}
            {workspace.is_default && <span className="badge badge--quiet">Default</span>}
          </div>
          <div className="provider-row__meta">
            <span className="mono">{workspace.path}</span>
            <span>{used}</span>
          </div>
        </div>
      )}
      {!isEditing && (
        <div className="provider-row__actions">
          <button
            type="button"
            className="icon-btn"
            onClick={() => setEditing(true)}
            aria-label={`Rename ${workspace.name}`}
          >
            <Pencil size={16} aria-hidden />
          </button>
          {!workspace.is_default && (
            <button
              type="button"
              className="icon-btn"
              onClick={onForget}
              aria-label={`Forget ${workspace.name}`}
            >
              <Trash2 size={16} aria-hidden />
            </button>
          )}
        </div>
      )}
    </li>
  );
}
