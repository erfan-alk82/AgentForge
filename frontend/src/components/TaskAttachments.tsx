import { useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronRight,
  File,
  FileUp,
  Folder,
  FolderSearch,
  Home,
  Link2,
  Paperclip,
  Search,
  X,
} from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { FileList as WorkspaceFiles, Run, Workspace } from "../api/types";
import { firstLine, formatBytes, relativeTime, STATUS_LABEL } from "../lib/format";
import { Drawer } from "./Drawer";

export type Upload = { name: string; size: number; content_base64: string };

export const MAX_UPLOADS = 10;
const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
const MAX_UPLOAD_TOTAL = 25 * 1024 * 1024;
const MAX_FILES = 20;
const MAX_CONTEXT = 5;
const FIND_DELAY_MS = 250;

function readAsBase64(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
    reader.onerror = () => reject(reader.error ?? new Error("read failed"));
    reader.readAsDataURL(file);
  });
}

/** Read picked or dropped files within the limits; returns the new list or an error. */
export async function addUploads(
  current: readonly Upload[],
  files: Iterable<File>,
): Promise<{ uploads: Upload[]; error: string | null }> {
  const next = [...current];
  let total = next.reduce((sum, u) => sum + u.size, 0);
  for (const file of files) {
    if (next.length >= MAX_UPLOADS) return { uploads: next, error: `Attach at most ${MAX_UPLOADS} files.` };
    if (file.size > MAX_UPLOAD_BYTES) return { uploads: next, error: `${file.name} is larger than 10 MB.` };
    if (total + file.size > MAX_UPLOAD_TOTAL) {
      return { uploads: next, error: "Attached files are larger than 25 MB in total." };
    }
    if (next.some((u) => u.name === file.name && u.size === file.size)) continue;
    next.push({ name: file.name, size: file.size, content_base64: await readAsBase64(file) });
    total += file.size;
  }
  return { uploads: next, error: null };
}

type Props = {
  workspace: Workspace | undefined;
  runs: readonly Run[];
  files: readonly string[];
  onFilesChange: (paths: string[]) => void;
  uploads: readonly Upload[];
  onUploadsChange: (uploads: Upload[]) => void;
  contextIds: readonly string[];
  onContextChange: (ids: string[]) => void;
};

/** Toolbar and chips under the task box: uploads, workspace files and earlier tasks. */
export function TaskAttachments({
  workspace,
  runs,
  files,
  onFilesChange,
  uploads,
  onUploadsChange,
  contextIds,
  onContextChange,
}: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [panel, setPanel] = useState<"files" | "context" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const taskOf = (id: string) => runs.find((r) => r.id === id)?.task ?? "Earlier task";
  const hasItems = files.length + uploads.length + contextIds.length > 0;

  const pick = async (list: FileList | null) => {
    if (!list) return;
    const result = await addUploads(uploads, Array.from(list));
    onUploadsChange(result.uploads);
    setError(result.error);
  };

  return (
    <div className="attach">
      <div className="attach__bar" role="toolbar" aria-label="Add to the task">
        <input
          ref={inputRef}
          type="file"
          multiple
          className="visually-hidden"
          tabIndex={-1}
          aria-hidden
          onChange={(e) => {
            void pick(e.target.files);
            e.target.value = "";
          }}
        />
        <button type="button" className="attach__btn" onClick={() => inputRef.current?.click()}>
          <FileUp size={15} aria-hidden /> Attach files
        </button>
        <button
          type="button"
          className="attach__btn"
          onClick={() => setPanel("files")}
          disabled={!workspace}
        >
          <FolderSearch size={15} aria-hidden /> From workspace
        </button>
        <button type="button" className="attach__btn" onClick={() => setPanel("context")}>
          <Link2 size={15} aria-hidden /> Earlier tasks
        </button>
        <span className="attach__hint">or drop files here</span>
      </div>
      {error && (
        <p className="field__error" role="alert">
          {error}
        </p>
      )}
      {hasItems && (
        <ul className="attach__chips" aria-label="Added to the task">
          {uploads.map((u) => (
            <li key={`u-${u.name}`} className="attach-chip">
              <Paperclip size={13} aria-hidden />
              <span className="attach-chip__label">{u.name}</span>
              <span className="attach-chip__meta">{formatBytes(u.size)}</span>
              <button
                type="button"
                className="attach-chip__remove"
                aria-label={`Remove ${u.name}`}
                onClick={() => onUploadsChange(uploads.filter((x) => x !== u))}
              >
                <X size={12} aria-hidden />
              </button>
            </li>
          ))}
          {files.map((path) => (
            <li key={`f-${path}`} className="attach-chip">
              <File size={13} aria-hidden />
              <span className="attach-chip__label mono">{path}</span>
              <button
                type="button"
                className="attach-chip__remove"
                aria-label={`Remove ${path}`}
                onClick={() => onFilesChange(files.filter((x) => x !== path))}
              >
                <X size={12} aria-hidden />
              </button>
            </li>
          ))}
          {contextIds.map((id) => (
            <li key={`c-${id}`} className="attach-chip attach-chip--context">
              <Link2 size={13} aria-hidden />
              <span className="attach-chip__label">{firstLine(taskOf(id))}</span>
              <button
                type="button"
                className="attach-chip__remove"
                aria-label={`Remove context: ${firstLine(taskOf(id))}`}
                onClick={() => onContextChange(contextIds.filter((x) => x !== id))}
              >
                <X size={12} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}

      {workspace && (
        <WorkspaceFilesDrawer
          isOpen={panel === "files"}
          workspace={workspace}
          value={files}
          onChange={onFilesChange}
          onClose={() => setPanel(null)}
        />
      )}
      <ContextDrawer
        isOpen={panel === "context"}
        runs={runs}
        value={contextIds}
        onChange={onContextChange}
        onClose={() => setPanel(null)}
      />
    </div>
  );
}

function WorkspaceFilesDrawer({
  isOpen,
  workspace,
  value,
  onChange,
  onClose,
}: {
  isOpen: boolean;
  workspace: Workspace;
  value: readonly string[];
  onChange: (paths: string[]) => void;
  onClose: () => void;
}) {
  const [path, setPath] = useState("");
  const [listing, setListing] = useState<WorkspaceFiles | null>(null);
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<string[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const isFull = value.length >= MAX_FILES;

  useEffect(() => {
    if (!isOpen) return;
    let isCurrent = true;
    api
      .workspaceFiles(workspace.id, path)
      .then((result) => isCurrent && (setListing(result), setError(null)))
      .catch((err: unknown) => isCurrent && setError(errorMessage(err)));
    return () => {
      isCurrent = false;
    };
  }, [isOpen, workspace.id, path]);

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

  const toggle = (file: string) =>
    onChange(value.includes(file) ? value.filter((v) => v !== file) : [...value, file]);

  const fileRow = (file: string, label: string, meta?: string) => {
    const isOn = value.includes(file);
    return (
      <li key={file}>
        <label className="check pick-row" data-disabled={!isOn && isFull}>
          <input type="checkbox" checked={isOn} disabled={!isOn && isFull} onChange={() => toggle(file)} />
          <span className="check__label">
            <File size={13} aria-hidden /> <span className="mono">{label}</span>
          </span>
          {meta && <span className="check__hint">{meta}</span>}
        </label>
      </li>
    );
  };

  const crumbs = path ? path.split("/") : [];

  return (
    <Drawer
      isOpen={isOpen}
      title="Files from the workspace"
      description={`The agents get these files' content up front. ${workspace.name}: ${workspace.path}`}
      onClose={onClose}
      size="lg"
      footer={
        <>
          <span className="drawer__foot-start field__hint" role="status">
            {value.length} of {MAX_FILES} selected
          </span>
          <button type="button" className="btn btn--primary" onClick={onClose}>
            Done
          </button>
        </>
      }
    >
      <div className="search-field">
        <Search size={15} aria-hidden />
        <label className="visually-hidden" htmlFor="pick-find">
          Find files
        </label>
        <input
          id="pick-find"
          type="search"
          className="input"
          placeholder="Find: *.py, README, src/api…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>
      {error && (
        <p className="notice notice--error" role="alert">
          {error}
        </p>
      )}
      {found ? (
        found.length === 0 ? (
          <p className="sidebar__empty">No files match.</p>
        ) : (
          <ul className="pick-list">{found.map((file) => fileRow(file, file))}</ul>
        )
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
                  onClick={() => setPath(crumbs.slice(0, index + 1).join("/"))}
                >
                  {part}
                </button>
              </span>
            ))}
          </nav>
          {!listing && !error && <p className="working">Loading…</p>}
          {listing && listing.entries.length === 0 && (
            <p className="sidebar__empty">This folder is empty.</p>
          )}
          {listing && listing.entries.length > 0 && (
            <ul className="pick-list">
              {listing.entries.map((entry) =>
                entry.kind === "dir" ? (
                  <li key={entry.path}>
                    <button type="button" className="file-row" onClick={() => setPath(entry.path)}>
                      <Folder size={14} aria-hidden className="file-row__dir" />
                      <span className="file-row__name">{entry.name}</span>
                      <ChevronRight size={14} aria-hidden />
                    </button>
                  </li>
                ) : (
                  fileRow(entry.path, entry.name, entry.size !== null ? formatBytes(entry.size) : undefined)
                ),
              )}
            </ul>
          )}
        </>
      )}
    </Drawer>
  );
}

function ContextDrawer({
  isOpen,
  runs,
  value,
  onChange,
  onClose,
}: {
  isOpen: boolean;
  runs: readonly Run[];
  value: readonly string[];
  onChange: (ids: string[]) => void;
  onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const finished = useMemo(
    () => runs.filter((r) => r.status === "completed" || r.status === "failed"),
    [runs],
  );
  const needle = query.trim().toLowerCase();
  const shown = needle ? finished.filter((r) => r.task.toLowerCase().includes(needle)) : finished;
  const isFull = value.length >= MAX_CONTEXT;
  const toggle = (id: string) =>
    onChange(value.includes(id) ? value.filter((v) => v !== id) : [...value, id]);

  return (
    <Drawer
      isOpen={isOpen}
      title="Context from earlier tasks"
      description={`Their task and outcome are given to the agents as background. Up to ${MAX_CONTEXT}.`}
      onClose={onClose}
      size="lg"
      footer={
        <>
          <span className="drawer__foot-start field__hint" role="status">
            {value.length} of {MAX_CONTEXT} selected
          </span>
          {value.length > 0 && (
            <button type="button" className="btn btn--ghost" onClick={() => onChange([])}>
              Clear
            </button>
          )}
          <button type="button" className="btn btn--primary" onClick={onClose}>
            Done
          </button>
        </>
      }
    >
      {finished.length === 0 ? (
        <div className="empty">
          <h3 className="empty__title">No finished tasks yet</h3>
          <p>When a task completes or fails, you can reuse what it learned here.</p>
        </div>
      ) : (
        <>
          <div className="search-field">
            <Search size={15} aria-hidden />
            <label className="visually-hidden" htmlFor="context-search">
              Search earlier tasks
            </label>
            <input
              id="context-search"
              type="search"
              className="input"
              placeholder="Search earlier tasks"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          {shown.length === 0 ? (
            <p className="sidebar__empty">No tasks match “{query}”.</p>
          ) : (
            <ul className="pick-list">
              {shown.map((run) => {
                const isOn = value.includes(run.id);
                return (
                  <li key={run.id}>
                    <label className="check pick-row" data-disabled={!isOn && isFull}>
                      <input
                        type="checkbox"
                        checked={isOn}
                        disabled={!isOn && isFull}
                        onChange={() => toggle(run.id)}
                      />
                      <span className="check__label">
                        <span className="status-dot" data-status={run.status} aria-hidden />
                        {firstLine(run.task)}
                      </span>
                      <span className="check__hint">
                        {STATUS_LABEL[run.status]} · {relativeTime(run.created_at)} ·{" "}
                        <span className="mono">{run.workspace}</span>
                      </span>
                    </label>
                  </li>
                );
              })}
            </ul>
          )}
        </>
      )}
    </Drawer>
  );
}
