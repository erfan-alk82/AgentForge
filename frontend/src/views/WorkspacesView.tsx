import { useId, useRef, useState } from "react";
import { useDiscardGuard } from "../hooks/useDiscardGuard";
import {
  Check,
  Folder,
  FolderPlus,
  GitPullRequest,
  Pencil,
  Search,
  Star,
  Trash2,
  X,
  XCircle,
} from "lucide-react";
import { api, errorMessage } from "../api/client";
import { LoadError, LoadingState } from "../components/States";
import { ClearButton } from "../components/ui/ClearButton";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";
import type { Workspace } from "../api/types";
import { Drawer } from "../components/Drawer";
import { FolderBrowser } from "../components/FolderBrowser";
import { WorkspaceDetail } from "../components/WorkspaceDetail";
import type { Resource } from "../hooks/useResource";
import { relativeTime } from "../lib/format";

type Props = { workspaces: Resource<Workspace[]>; roots: readonly string[] };
const SEARCH_MIN = 6;

function parentOf(path: string): string {
  const parts = path.split(/[\\/]/);
  parts.pop();
  return parts.join(path.includes("\\") ? "\\" : "/") || path;
}

export function WorkspacesView({ workspaces, roots }: Props) {
  const [isBrowsing, setBrowsing] = useState(false);
  const [isCloning, setCloning] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [isRenaming, setRenaming] = useState(false);
  const [query, setQuery] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isMakingDefault, setMakingDefault] = useState(false);
  const renameRef = useRef<HTMLButtonElement>(null);
  const stopRenaming = () => {
    setRenaming(false);
    // The Rename button is back after this render.
    window.requestAnimationFrame(() => renameRef.current?.focus());
  };
  const list = workspaces.data ?? [];
  const selected =
    list.find((w) => w.id === selectedId) ?? list.find((w) => w.is_default) ?? list[0];
  const needle = query.trim().toLowerCase();
  const shown = needle
    ? list.filter((w) => `${w.name} ${w.path}`.toLowerCase().includes(needle))
    : list;
  const defaultParent = roots[0] ?? parentOf(list.find((w) => w.is_default)?.path ?? "");

  const act = async (action: () => Promise<unknown>): Promise<boolean> => {
    setError(null);
    try {
      await action();
      await workspaces.reload();
      return true;
    } catch (err) {
      setError(errorMessage(err));
      return false;
    }
  };

  const add = async (path: string, name: string, create: boolean) => {
    const created = await api.createWorkspace({ name, path, create_folder: create });
    setBrowsing(false);
    await workspaces.reload();
    setSelectedId(created.id);
  };

  const forget = async (workspace: Workspace) => {
    const confirmed = await confirmAction({
      message: `Forget “${workspace.name}”? The folder and its files stay on disk.`,
      confirmLabel: "Forget workspace",
      tone: "danger",
    });
    if (!confirmed) return;
    setSelectedId(null);
    void act(async () => {
      await api.deleteWorkspace(workspace.id);
      toast("Workspace forgotten");
    });
  };

  return (
    <div className="page page--wide">
      <header className="page__header">
        <div>
          <h1 className="page__title">Workspaces</h1>
          <p className="page__lede">
            Folders the agents may work in. Each task is confined to one of them.
            {roots.length > 0 && (
              <>
                {" "}
                Allowed location: <span className="mono">{roots.join(", ")}</span>
              </>
            )}
          </p>
        </div>
        <div className="page__actions">
          <button type="button" className="btn" onClick={() => setCloning(true)}>
            <GitPullRequest size={16} aria-hidden /> Clone from GitHub
          </button>
          <button type="button" className="btn btn--primary" onClick={() => setBrowsing(true)}>
            <FolderPlus size={16} aria-hidden /> Add folder
          </button>
        </div>
      </header>

      {error && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> {error}
        </div>
      )}
      {workspaces.error && !workspaces.data && (
        <LoadError message={workspaces.error} onRetry={workspaces.reload} />
      )}
      {workspaces.loading && !workspaces.data && <LoadingState label="Loading workspaces…" />}

      {workspaces.data && list.length === 0 && (
        <div className="empty">
          <h2 className="empty__title">No workspaces yet</h2>
          <p>Add a folder or clone a repository for the agents to work in.</p>
        </div>
      )}

      {list.length > 0 && (
        <div className="ws-layout">
          <nav className="ws-list" aria-label="Workspaces">
            {list.length >= SEARCH_MIN && (
              <div className="search-field">
                <Search size={14} aria-hidden />
                <label className="visually-hidden" htmlFor="ws-search">
                  Filter workspaces
                </label>
                <input
                  id="ws-search"
                  type="search"
                  className="input"
                  placeholder="Filter"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
                <ClearButton value={query} onClear={() => setQuery("")} />
              </div>
            )}
            {shown.map((w) => (
              <button
                key={w.id}
                type="button"
                className="ws-list__item"
                aria-current={selected?.id === w.id ? "true" : undefined}
                onClick={() => {
                  setSelectedId(w.id);
                  setRenaming(false);
                }}
              >
                <span className="ws-list__name">
                  <Folder size={14} aria-hidden /> {w.name}
                  {w.is_default && (
                    <span className="tag tag--accent">
                      <Star size={10} aria-hidden /> Default
                    </span>
                  )}
                </span>
                <span className="ws-list__meta">
                  {w.last_used_at ? `Used ${relativeTime(w.last_used_at)}` : "Never used"}
                </span>
              </button>
            ))}
            {shown.length === 0 && (
              <p className="sidebar__empty" role="status">
                No workspaces match.
              </p>
            )}
          </nav>

          {selected && (
            <div className="ws-main">
              <div className="ws-actions">
                {isRenaming ? (
                  <RenameForm
                    workspace={selected}
                    onCancel={stopRenaming}
                    onSave={async (name) => {
                      // A failed save leaves the form open with what was typed.
                      const saved = await act(() =>
                        api.renameWorkspace(selected.id, name, selected.is_default),
                      );
                      if (saved) stopRenaming();
                    }}
                  />
                ) : (
                  <>
                    <button
                      ref={renameRef}
                      type="button"
                      className="btn btn--ghost"
                      onClick={() => setRenaming(true)}
                    >
                      <Pencil size={15} aria-hidden /> Rename
                    </button>
                    {!selected.is_default && (
                      <button
                        type="button"
                        className="btn btn--ghost"
                        disabled={isMakingDefault}
                        onClick={async () => {
                          setMakingDefault(true);
                          await act(() => api.renameWorkspace(selected.id, selected.name, true));
                          setMakingDefault(false);
                        }}
                      >
                        <Star size={15} aria-hidden />{" "}
                        {isMakingDefault ? "Saving…" : "Make default"}
                      </button>
                    )}
                    {!selected.is_default && (
                      <button
                        type="button"
                        className="btn btn--ghost btn--danger"
                        onClick={() => forget(selected)}
                      >
                        <Trash2 size={15} aria-hidden /> Forget
                      </button>
                    )}
                  </>
                )}
              </div>
              <WorkspaceDetail key={selected.id} workspace={selected} />
            </div>
          )}
        </div>
      )}

      <FolderBrowser isOpen={isBrowsing} onClose={() => setBrowsing(false)} onPick={add} />
      <CloneDrawer
        isOpen={isCloning}
        defaultParent={defaultParent}
        onClose={() => setCloning(false)}
        onCloned={async (workspace) => {
          setCloning(false);
          await workspaces.reload();
          setSelectedId(workspace.id);
        }}
      />
    </div>
  );
}

function RenameForm({
  workspace,
  onSave,
  onCancel,
}: {
  workspace: Workspace;
  onSave: (name: string) => Promise<void>;
  onCancel: () => void;
}) {
  const [name, setName] = useState(workspace.name);
  const [isSaving, setSaving] = useState(false);
  return (
    <form
      className="inline-edit"
      onSubmit={async (e) => {
        e.preventDefault();
        if (!name.trim() || isSaving) return;
        setSaving(true);
        await onSave(name.trim());
        setSaving(false);
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape" && !isSaving) onCancel();
      }}
    >
      <label className="visually-hidden" htmlFor="ws-rename">
        Workspace name
      </label>
      <input
        id="ws-rename"
        className="input"
        value={name}
        maxLength={80}
        onChange={(e) => setName(e.target.value)}
        autoFocus
      />
      <button
        type="submit"
        className="icon-btn"
        aria-label="Save name"
        aria-busy={isSaving}
        disabled={isSaving || !name.trim()}
      >
        <Check size={16} aria-hidden />
      </button>
      <button type="button" className="icon-btn" aria-label="Cancel renaming" onClick={onCancel}>
        <X size={16} aria-hidden />
      </button>
    </form>
  );
}

function CloneDrawer({
  isOpen,
  defaultParent,
  onClose,
  onCloned,
}: {
  isOpen: boolean;
  defaultParent: string;
  onClose: () => void;
  onCloned: (workspace: Workspace) => Promise<void>;
}) {
  const id = useId();
  const [repo, setRepo] = useState("");
  const [parent, setParent] = useState<string | null>(null);
  const [folder, setFolder] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isWorking, setWorking] = useState(false);
  const target = parent ?? defaultParent;
  const repoRef = useRef<HTMLInputElement>(null);
  const [isRepoMissing, setRepoMissing] = useState(false);
  const close = useDiscardGuard(
    repo !== "" || folder !== "" || parent !== null,
    () => {
      setRepo("");
      setFolder("");
      setParent(null);
      setError(null);
      setRepoMissing(false);
      onClose();
    },
    isWorking,
  );

  const clone = async () => {
    if (!repo.trim()) {
      setRepoMissing(true);
      repoRef.current?.focus();
      return;
    }
    setWorking(true);
    setError(null);
    try {
      const workspace = await api.cloneWorkspace({
        repo: repo.trim(),
        parent: target,
        folder: folder.trim() || undefined,
      });
      setRepo("");
      setFolder("");
      await onCloned(workspace);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setWorking(false);
    }
  };

  return (
    <Drawer
      isOpen={isOpen}
      title="Clone from GitHub"
      description="Download a repository into a new folder and add it as a workspace."
      onClose={() => void close()}
      onSubmit={() => void clone()}
      footer={
        <>
          <button type="button" className="btn btn--ghost" onClick={() => void close()}>
            Cancel
          </button>
          <button type="submit" className="btn btn--primary" disabled={isWorking}>
            {isWorking ? "Cloning…" : "Clone"}
          </button>
        </>
      }
    >
      {error && (
        <p className="notice notice--error" role="alert">
          {error}
        </p>
      )}
      <div className="field">
        <label className="field__label" htmlFor={`${id}-repo`}>
          Repository
        </label>
        <input
          ref={repoRef}
          id={`${id}-repo`}
          className="input mono"
          value={repo}
          placeholder="owner/name or https://github.com/owner/name"
          aria-invalid={isRepoMissing}
          aria-describedby={isRepoMissing ? `${id}-repo-error` : undefined}
          onChange={(e) => {
            setRepo(e.target.value);
            setRepoMissing(false);
          }}
        />
        {isRepoMissing && (
          <span className="field__error" id={`${id}-repo-error`} role="alert">
            Enter a repository such as owner/name.
          </span>
        )}
        <span className="field__hint">Private repositories need GitHub connected in Integrations.</span>
      </div>
      <div className="field">
        <label className="field__label" htmlFor={`${id}-parent`}>
          Put it inside
        </label>
        <input
          id={`${id}-parent`}
          className="input mono"
          value={target}
          onChange={(e) => setParent(e.target.value)}
        />
      </div>
      <div className="field">
        <label className="field__label" htmlFor={`${id}-folder`}>
          Folder name{" "}
          <span className="field__hint">· optional, defaults to the repository name</span>
        </label>
        <input
          id={`${id}-folder`}
          className="input mono"
          value={folder}
          maxLength={100}
          onChange={(e) => setFolder(e.target.value)}
        />
      </div>
    </Drawer>
  );
}
