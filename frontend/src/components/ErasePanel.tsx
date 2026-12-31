import { useState } from "react";
import { Trash2 } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { ErasePreview, EraseScope } from "../api/types";
import { useResource } from "../hooks/useResource";
import { download } from "../lib/download";

const COUNTED: Record<string, string> = {
  runs: "Tasks",
  chats: "Chats",
  chat_messages: "Chat messages",
  workflows: "Workflows",
  workspaces: "Workspace entries (the folders stay)",
  memory_items: "Memories",
  specs: "Specifications",
  tasks: "Tracker tasks",
  agents: "Agents",
  skills: "Skills",
  providers: "Model providers and their keys",
  mcp_servers: "MCP servers",
  projects: "Other projects",
};

const reload = () => window.location.reload();

/** Delete everything: the current project (its owner) or the installation (an admin). */
export function ErasePanel({ onErased = reload }: { onErased?: () => void }) {
  const projects = useResource(api.projects);
  const me = useResource(api.me);
  const [preview, setPreview] = useState<ErasePreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const current = Array.isArray(projects.data)
    ? projects.data.find((project) => project.current)
    : undefined;
  if (current?.role !== "owner") return null;

  const open = async (scope: EraseScope) => {
    setError(null);
    try {
      setPreview(await api.previewErase(scope));
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <section className="split" aria-labelledby="erase-title">
      <div className="split__intro">
        <h3 className="panel__title" id="erase-title">
          <Trash2 size={16} aria-hidden /> Delete everything
        </h3>
        <p className="field__hint">
          You see what would be deleted before anything happens. It can’t be undone.
        </p>
      </div>
      <div className="split__body panel stack">
        {preview ? (
          <EraseForm
            key={preview.scope}
            preview={preview}
            onCancel={() => setPreview(null)}
            onErased={onErased}
          />
        ) : (
          <div className="form-actions">
            <button type="button" className="btn btn--danger" onClick={() => void open("project")}>
              Delete {current.name}’s data…
            </button>
            {me.data?.is_admin && (
              <button
                type="button"
                className="btn btn--danger"
                onClick={() => void open("installation")}
              >
                Delete the whole installation’s data…
              </button>
            )}
          </div>
        )}
        {error && (
          <p dir="auto" className="field__error" role="alert">
            {error}
          </p>
        )}
      </div>
    </section>
  );
}

function EraseForm({
  preview,
  onCancel,
  onErased,
}: {
  preview: ErasePreview;
  onCancel: () => void;
  onErased: () => void;
}) {
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const everything = preview.scope === "installation";
  const counted = Object.entries(COUNTED).filter(([table]) => (preview.counts[table] ?? 0) > 0);

  const exportFirst = async () => {
    setError(null);
    try {
      const data = await api.exportData(true);
      download("agentforge-export.json", JSON.stringify(data, null, 1));
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const erase = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await api.erase(preview.scope, typed);
      onErased();
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  };

  return (
    <form className="stack" onSubmit={(event) => void erase(event)}>
      <div>
        <p>This deletes:</p>
        <ul>
          {counted.map(([table, label]) => (
            <li key={table}>
              {label}: {preview.counts[table]}
            </li>
          ))}
        </ul>
        <p className="field__hint">
          Also their timelines and history, and{" "}
          {everything
            ? "all settings, including the backup schedule and connected GitHub accounts."
            : "the project’s settings."}
        </p>
      </div>
      <div>
        <p>This stays:</p>
        <ul>
          {preview.remains.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </div>
      <div className="form-actions">
        <button type="button" className="btn" onClick={() => void exportFirst()}>
          Export first
        </button>
      </div>
      {everything && (
        <p className="field__hint">
          The export covers only the current project. For everything, make a backup first.
        </p>
      )}
      {preview.running > 0 && (
        <p className="field__error" role="alert">
          {preview.running} tasks are running. Wait for them to finish, or cancel them.
        </p>
      )}
      <label className="field">
        <span className="field__label">Type {preview.confirm} to confirm</span>
        <input
          className="input"
          value={typed}
          autoComplete="off"
          spellCheck={false}
          onChange={(event) => setTyped(event.target.value)}
        />
      </label>
      {error && (
        <p dir="auto" className="field__error" role="alert">
          {error}
        </p>
      )}
      <div className="form-actions">
        <button
          type="submit"
          className="btn btn--danger"
          disabled={busy || typed !== preview.confirm || preview.running > 0}
          aria-busy={busy}
        >
          {busy ? "Deleting…" : "Delete everything"}
        </button>
        <button type="button" className="btn" disabled={busy} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
