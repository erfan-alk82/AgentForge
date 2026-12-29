import { useState } from "react";
import {
  ArrowRight,
  ExternalLink,
  GitPullRequest,
  Play,
  Trash2,
  Unlock,
} from "lucide-react";
import { api, ApiError, errorMessage } from "../api/client";
import type { ProjectTask } from "../api/types";
import { routeHref } from "../hooks/useHashRoute";
import { useProjectEvents } from "../hooks/useProjectEvents";
import { useResource } from "../hooks/useResource";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";
import { PullRequestDrawer } from "./PullRequestDrawer";
import { CiState } from "./CiState";
import { LoadError } from "./States";

const COLUMNS: { title: string; of: (task: ProjectTask) => boolean }[] = [
  { title: "Ready", of: (task) => task.status === "todo" && task.ready },
  { title: "In progress", of: (task) => task.status === "in_progress" },
  { title: "Held", of: (task) => task.status === "todo" && !task.ready && !!task.claimed_by },
  { title: "Blocked", of: (task) => task.status === "todo" && !task.ready && !task.claimed_by },
  { title: "Done", of: (task) => task.status === "done" },
];

/** The project's work, by whether it can be started. */
export function TaskBoard() {
  const tasks = useResource(api.listTasks, 10_000);
  useProjectEvents(["task.", "run.", "spec."], tasks.reload);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [publishing, setPublishing] = useState<ProjectTask | null>(null);
  const list = Array.isArray(tasks.data) ? tasks.data : [];
  const titles = new Map(list.map((task) => [task.id, task.title]));
  if (tasks.error && !tasks.data) {
    return <LoadError message={tasks.error} onRetry={tasks.reload} />;
  }
  if (list.length === 0) return null;

  const act = async (
    id: string,
    action: (taskId: string) => Promise<unknown>,
    done: string,
  ) => {
    setError(null);
    setBusy(id);
    try {
      await action(id);
      toast(done);
      await tasks.reload();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const release = async (task: ProjectTask) => {
    const confirmed = await confirmAction({
      message: `Release “${task.title}”? ${task.claimed_by} no longer holds it, and someone else can start it.`,
      confirmLabel: "Release task",
    });
    if (confirmed) await act(task.id, api.releaseTask, "Task released");
  };

  // The server refuses to lose work; only then is the person asked to allow exactly that.
  const removeCopy = async (task: ProjectTask) => {
    const confirmed = await confirmAction({
      message: `Remove the working copy of “${task.title}”? Committed and pushed work is kept.`,
      confirmLabel: "Remove copy",
    });
    if (!confirmed) return;
    await act(
      task.id,
      async (id) => {
        try {
          await api.removeWorktree(id, false);
        } catch (err) {
          const atRisk =
            err instanceof ApiError &&
            ["worktree_uncommitted", "worktree_unpushed"].includes(err.code);
          if (!atRisk) throw err;
          const discard = await confirmAction({
            message: `${err.message} Delete it anyway? This work can't be recovered.`,
            confirmLabel: "Delete the work",
            tone: "danger",
          });
          if (!discard) throw err;
          await api.removeWorktree(id, true);
        }
      },
      "Working copy removed",
    );
  };

  return (
    <section className="tasks" aria-labelledby="tasks-title">
      <h2 className="panel__title tasks__title" id="tasks-title">
        Project tasks
      </h2>
      {error && (
        <p className="field__error" role="alert">
          {error}
        </p>
      )}
      {COLUMNS.map((column) => {
        const rows = list.filter(column.of);
        if (rows.length === 0) return null;
        return (
          <div key={column.title}>
            <h3 className="section-title tasks__group">
              {column.title} <span className="count">{rows.length}</span>
            </h3>
            <ul className="provider-list">
              {rows.map((task) => (
                <li key={task.id} className="provider-row">
                  <div>
                    <p className="provider-row__name">{task.title}</p>
                    <p className="provider-row__meta">
                      {task.tier && task.tier !== "default" && (
                        <span>
                          {task.tier} tier{task.tier_reason ? `: ${task.tier_reason}` : ""}
                        </span>
                      )}
                      {task.status === "todo" && !task.ready && task.depends_on.length > 0 && (
                        <span>
                          after{" "}
                          {task.depends_on
                            .map((id) => titles.get(id) ?? "another task")
                            .join(", ")}
                        </span>
                      )}
                      {task.claimed_by && <span>held by {task.claimed_by}</span>}
                      {task.branch && <span className="mono">{task.branch}</span>}
                    </p>
                    {task.ci && <CiState ci={task.ci} />}
                  </div>
                  <div className="provider-row__actions">
                    {task.run_id && (
                      <a className="btn btn--ghost" href={routeHref.run(task.run_id)}>
                        Open task <ArrowRight size={14} aria-hidden />
                      </a>
                    )}
                    {task.claimed_by && task.status === "todo" && (
                      <button
                        className="btn"
                        type="button"
                        disabled={busy !== null}
                        aria-label={`Release ${task.title}`}
                        onClick={() => void release(task)}
                      >
                        <Unlock size={14} aria-hidden /> Release
                      </button>
                    )}
                    {task.status === "todo" && task.ready && (
                      <button
                        className="btn"
                        type="button"
                        disabled={busy !== null}
                        aria-label={`Start ${task.title}`}
                        onClick={() => void act(task.id, api.startTask, "Task started")}
                      >
                        <Play size={14} aria-hidden />
                        {busy === task.id ? "Starting…" : "Start"}
                      </button>
                    )}
                    {task.pr_url && (
                      <a
                        className="btn btn--ghost"
                        href={task.pr_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        View pull request <ExternalLink size={14} aria-hidden />
                      </a>
                    )}
                    {task.worktree && task.status !== "in_progress" && (
                      <button
                        className="btn btn--ghost"
                        type="button"
                        disabled={busy !== null}
                        aria-label={`Remove the working copy of ${task.title}`}
                        onClick={() => void removeCopy(task)}
                      >
                        <Trash2 size={14} aria-hidden /> Remove copy
                      </button>
                    )}
                    {task.status === "done" && task.spec_id !== "" && (
                      <button
                        className="btn"
                        type="button"
                        aria-label={`Pull request for ${task.title}`}
                        onClick={() => setPublishing(task)}
                      >
                        <GitPullRequest size={14} aria-hidden /> Pull request
                      </button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </div>
        );
      })}
      {publishing && (
        <PullRequestDrawer
          task={publishing}
          onClose={() => setPublishing(null)}
          onPublished={tasks.reload}
        />
      )}
    </section>
  );
}
