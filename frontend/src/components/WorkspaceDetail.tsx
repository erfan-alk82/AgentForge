import { useEffect, useState } from "react";
import {
  ChevronRight,
  Copy,
  File,
  Folder,
  GitBranch,
  GitCommit,
  Home,
  Play,
  Search,
  XCircle,
} from "lucide-react";
import { api, errorMessage } from "../api/client";
import type {
  FileEntry,
  FileList,
  FilePreview,
  Workspace,
  WorkspaceOverview,
} from "../api/types";
import { routeHref } from "../hooks/useHashRoute";
import { useResource } from "../hooks/useResource";
import { firstLine, formatBytes, relativeTime, STATUS_LABEL } from "../lib/format";
import { Drawer } from "./Drawer";
import { ProjectMemoryPanel } from "./ProjectMemoryPanel";

type Tab = "overview" | "files" | "tasks" | "memory";
const TOP_TYPES = 6;
const FIND_DELAY_MS = 250;

type Props = { workspace: Workspace };

export function WorkspaceDetail({ workspace }: Props) {
  const [tab, setTab] = useState<Tab>("overview");
  const overview = useResource(() => api.workspaceOverview(workspace.id));
  const [copied, setCopied] = useState(false);

  const copyPath = async () => {
    try {
      await navigator.clipboard.writeText(workspace.path);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  const tabs: { value: Tab; label: string }[] = [
    { value: "overview", label: "Overview" },
    { value: "files", label: "Files" },
    { value: "tasks", label: `Tasks${overview.data ? ` (${overview.data.run_count})` : ""}` },
    { value: "memory", label: "Project memory" },
  ];

  return (
    <section className="ws-detail" aria-labelledby="ws-detail-title">
      <header className="ws-detail__head">
        <div className="ws-detail__titles">
          <h2 className="ws-detail__title" id="ws-detail-title">
            {workspace.name}
          </h2>
          <button type="button" className="ws-detail__path" onClick={() => void copyPath()}>
            <span className="mono">{workspace.path}</span>
            <Copy size={12} aria-hidden />
            <span className="visually-hidden">Copy path</span>
          </button>
          <span className="field__hint" role="status">
            {copied ? "Path copied." : ""}
          </span>
        </div>
        <a className="btn btn--primary" href={`${routeHref.newTask}?workspace=${workspace.id}`}>
          <Play size={15} aria-hidden /> New task here
        </a>
      </header>

      <div className="tabs" role="tablist" aria-label={`${workspace.name} details`}>
        {tabs.map((t) => (
          <button
            key={t.value}
            type="button"
            role="tab"
            id={`ws-tab-${t.value}`}
            aria-selected={tab === t.value}
            aria-controls={`ws-panel-${t.value}`}
            className="tabs__tab"
            onClick={() => setTab(t.value)}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`ws-panel-${tab}`} aria-labelledby={`ws-tab-${tab}`}>
        {overview.error && !overview.data && (
          <div className="notice notice--error" role="alert">
            <XCircle size={16} aria-hidden /> {overview.error}
          </div>
        )}
        {tab === "overview" && <OverviewPanel overview={overview.data} loading={overview.loading} />}
        {tab === "files" && <FilesPanel workspace={workspace} />}
        {tab === "tasks" && <TasksPanel overview={overview.data} />}
        {tab === "memory" && <ProjectMemoryPanel key={workspace.id} workspace={workspace} />}
      </div>
    </section>
  );
}

function OverviewPanel({
  overview,
  loading,
}: {
  overview: WorkspaceOverview | undefined;
  loading: boolean;
}) {
  if (loading && !overview) return <p className="working">Scanning the folder…</p>;
  if (!overview) return null;
  if (!overview.exists) {
    return (
      <div className="notice notice--error" role="alert">
        <XCircle size={16} aria-hidden /> This folder no longer exists or is outside the allowed
        locations.
      </div>
    );
  }
  const stats = overview.stats;
  const types = stats?.extensions.slice(0, TOP_TYPES) ?? [];
  const total = Math.max(1, stats?.bytes ?? 1);
  const git = overview.git;

  return (
    <div className="stack">
      {stats && (
        <ul className="tiles" aria-label="Folder statistics">
          <li className="tile">
            <span className="tile__label">Files</span>
            <span className="tile__value">{stats.files.toLocaleString()}</span>
            <span className="tile__note">{stats.dirs.toLocaleString()} folders</span>
          </li>
          <li className="tile">
            <span className="tile__label">Size</span>
            <span className="tile__value">{formatBytes(stats.bytes)}</span>
            <span className="tile__note">{stats.truncated ? "partial: very large folder" : "excluding dependencies"}</span>
          </li>
          <li className="tile">
            <span className="tile__label">Tasks</span>
            <span className="tile__value">{overview.run_count}</span>
            <span className="tile__note">
              {overview.last_run_at ? `last ${relativeTime(overview.last_run_at)}` : "none yet"}
            </span>
          </li>
        </ul>
      )}

      {types.length > 0 && (
        <section className="panel" aria-labelledby="ws-types">
          <h3 className="panel__title" id="ws-types">
            What's inside <span className="field__hint">· by size</span>
          </h3>
          <ul className="type-bars">
            {types.map((t) => {
              const share = (t.bytes / total) * 100;
              return (
                <li key={t.extension || "none"} className="type-bar">
                  <span className="type-bar__label mono">{t.extension ? `.${t.extension}` : "no extension"}</span>
                  <span className="type-bar__track" aria-hidden>
                    <span className="type-bar__fill" style={{ width: `${Math.max(1, share)}%` }} />
                  </span>
                  <span className="type-bar__value">
                    {formatBytes(t.bytes)} · {t.files} {t.files === 1 ? "file" : "files"}
                  </span>
                </li>
              );
            })}
          </ul>
          <p className="field__hint">
            Skips .git, node_modules, virtual environments and build output. Scanned with the{" "}
            {stats?.engine === "rust" ? "Rust" : "Python"} engine.
          </p>
        </section>
      )}

      <section className="panel" aria-labelledby="ws-git">
        <h3 className="panel__title" id="ws-git">
          Git
        </h3>
        {git?.repository_root && (
          <p className="field__hint">
            This folder is inside the repository at{" "}
            <span className="mono">{git.repository_root}</span>.
          </p>
        )}
        {git ? (
          <dl className="facts">
            <div>
              <dt>
                <GitBranch size={13} aria-hidden /> Branch
              </dt>
              <dd className="mono">{git.branch ?? "detached"}</dd>
            </div>
            <div>
              <dt>Uncommitted changes</dt>
              <dd>{git.changed_files === 0 ? "None" : `${git.changed_files} files`}</dd>
            </div>
            {git.last_commit && (
              <div>
                <dt>
                  <GitCommit size={13} aria-hidden /> Last commit
                </dt>
                <dd>
                  <span className="mono">{git.last_commit.sha}</span> {git.last_commit.subject} ·{" "}
                  {relativeTime(git.last_commit.date)}
                </dd>
              </div>
            )}
            {git.remote && (
              <div>
                <dt>Remote</dt>
                <dd className="mono">{git.remote}</dd>
              </div>
            )}
          </dl>
        ) : (
          <p className="field__hint">Not a git repository (or git is not installed).</p>
        )}
      </section>
    </div>
  );
}

function TasksPanel({
  overview,
}: {
  overview: WorkspaceOverview | undefined;
}) {
  if (!overview) return <p className="working">Loading tasks…</p>;
  if (overview.recent_runs.length === 0) {
    return (
      <div className="empty">
        <h3 className="empty__title">No tasks in this folder yet</h3>
        <p>Start one with “New task here”.</p>
      </div>
    );
  }
  return (
    <ul className="provider-list">
      {overview.recent_runs.map((run) => (
        <li key={run.id} className="provider-row">
          <a className="failure" href={routeHref.run(run.id)}>
            <span className="status-dot" data-status={run.status} aria-hidden />
            <span className="failure__task">{firstLine(run.task)}</span>
            <span className="field__hint">
              {STATUS_LABEL[run.status]} · {relativeTime(run.created_at)}
            </span>
          </a>
        </li>
      ))}
    </ul>
  );
}

function FilesPanel({ workspace }: { workspace: Workspace }) {
  const [path, setPath] = useState("");
  const [listing, setListing] = useState<FileList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<string[] | null>(null);
  const [preview, setPreview] = useState<FilePreview | null>(null);

  useEffect(() => {
    let isCurrent = true;
    setError(null);
    api
      .workspaceFiles(workspace.id, path)
      .then((result) => isCurrent && setListing(result))
      .catch((err: unknown) => isCurrent && setError(errorMessage(err)));
    return () => {
      isCurrent = false;
    };
  }, [workspace.id, path]);

  useEffect(() => {
    const q = query.trim();
    if (!q) {
      setFound(null);
      return;
    }
    let isCurrent = true;
    const timer = window.setTimeout(() => {
      api
        .findInWorkspace(workspace.id, q)
        .then((result) => isCurrent && setFound(result.paths))
        .catch((err: unknown) => isCurrent && setError(errorMessage(err)));
    }, FIND_DELAY_MS);
    return () => {
      isCurrent = false;
      window.clearTimeout(timer);
    };
  }, [workspace.id, query]);

  const open = async (filePath: string) => {
    try {
      setPreview(await api.workspaceFile(workspace.id, filePath));
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const crumbs = path ? path.split("/") : [];
  const onEntry = (entry: FileEntry) =>
    entry.kind === "dir" ? setPath(entry.path) : void open(entry.path);

  return (
    <div className="stack">
      <div className="search-field">
        <Search size={15} aria-hidden />
        <label className="visually-hidden" htmlFor="ws-find">
          Find files
        </label>
        <input
          id="ws-find"
          type="search"
          className="input"
          placeholder="Find files: *.py, README, src/api…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>
      {error && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> {error}
        </div>
      )}
      {found ? (
        <section aria-label="Matching files">
          <p className="field__hint" role="status">
            {found.length === 0 ? "No files match." : `${found.length} matching files`}
          </p>
          <ul className="file-list">
            {found.map((p) => (
              <li key={p}>
                <button type="button" className="file-row" onClick={() => void open(p)}>
                  <File size={14} aria-hidden /> <span className="mono">{p}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      ) : (
        <>
          <nav className="crumbs" aria-label="Folder path">
            <button type="button" className="crumbs__item" onClick={() => setPath("")}>
              <Home size={13} aria-hidden /> {workspace.name}
            </button>
            {crumbs.map((part, index) => (
              <span key={crumbs.slice(0, index + 1).join("/")} className="crumbs__part">
                <ChevronRight size={13} aria-hidden />
                <button
                  type="button"
                  className="crumbs__item"
                  aria-current={index === crumbs.length - 1 ? "location" : undefined}
                  onClick={() => setPath(crumbs.slice(0, index + 1).join("/"))}
                >
                  {part}
                </button>
              </span>
            ))}
          </nav>
          {!listing && !error && <p className="working">Loading…</p>}
          {listing && listing.entries.length === 0 && <p className="sidebar__empty">This folder is empty.</p>}
          {listing && (
            <ul className="file-list">
              {listing.entries.map((entry) => (
                <li key={entry.path}>
                  <button type="button" className="file-row" onClick={() => onEntry(entry)}>
                    {entry.kind === "dir" ? (
                      <Folder size={14} aria-hidden className="file-row__dir" />
                    ) : (
                      <File size={14} aria-hidden />
                    )}
                    <span className="file-row__name">{entry.name}</span>
                    <span className="file-row__meta">
                      {entry.size !== null ? formatBytes(entry.size) : ""}
                      {entry.modified ? ` · ${relativeTime(entry.modified)}` : ""}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {listing?.truncated && <p className="field__hint">Showing the first 1,000 entries.</p>}
        </>
      )}

      <Drawer
        isOpen={preview !== null}
        title={preview?.path.split("/").pop() ?? "File"}
        description={preview ? `${preview.path} · ${formatBytes(preview.size)}` : undefined}
        onClose={() => setPreview(null)}
        size="lg"
      >
        {preview?.binary && <p className="field__hint">This is a binary file; it cannot be shown.</p>}
        {preview?.text !== null && preview?.text !== undefined && (
          <pre className="code-block file-preview">{preview.text}</pre>
        )}
        {preview?.truncated && <p className="field__hint">Showing the first 256 KB.</p>}
      </Drawer>
    </div>
  );
}
