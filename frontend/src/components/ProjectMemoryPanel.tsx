import { useState } from "react";
import { XCircle } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Workspace } from "../api/types";
import { useResource } from "../hooks/useResource";

/** The workspace's projectmem summary, or the way to create its memory folder. */
export function ProjectMemoryPanel({ workspace }: { workspace: Workspace }) {
  const memory = useResource(() => api.projectMemory(workspace.id));
  const [isCreating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const initialize = async () => {
    setCreating(true);
    setError(null);
    try {
      await api.initProjectMemory(workspace.id);
      await memory.reload();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setCreating(false);
    }
  };

  const problem = error ?? (memory.data ? null : memory.error);
  return (
    <div className="stack">
      {problem && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> {problem}
        </div>
      )}
      {memory.loading && !memory.data && <p className="working">Loading project memory…</p>}
      {memory.data && !memory.data.initialized && (
        <div className="empty">
          <h3 className="empty__title">No project memory in this folder</h3>
          {memory.data.available ? (
            <>
              <p>
                projectmem keeps a log of issues, failed attempts and fixes in{" "}
                <code>.projectmem/</code>, so agents don’t repeat what already went wrong here.
                Creating it runs <code>pjm init</code> without git hooks or a file watcher.
              </p>
              <button
                type="button"
                className="btn btn--primary"
                disabled={isCreating}
                onClick={() => void initialize()}
              >
                {isCreating ? "Initializing…" : "Initialize project memory"}
              </button>
            </>
          ) : (
            <p>
              projectmem is missing from this installation. Run <code>uv sync</code> in{" "}
              <code>backend/</code> or rebuild the Docker image, then restart AgentForge.
            </p>
          )}
        </div>
      )}
      {memory.data?.initialized &&
        (memory.data.summary?.trim() ? (
          <section className="panel" aria-labelledby="ws-memory-summary">
            <h3 className="panel__title" id="ws-memory-summary">
              Summary <span className="field__hint">· .projectmem/summary.md</span>
            </h3>
            <pre className="code-block project-memory__summary" tabIndex={0}>
              {memory.data.summary}
            </pre>
          </section>
        ) : (
          <div className="empty">
            <h3 className="empty__title">No summary yet</h3>
            <p>projectmem writes it after the first issue, fix or note is recorded.</p>
          </div>
        ))}
    </div>
  );
}
