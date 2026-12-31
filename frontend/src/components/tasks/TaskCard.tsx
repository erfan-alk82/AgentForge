import type { ReactNode } from "react";
import {
  ArrowRight,
  ExternalLink,
  GitBranch,
  GitPullRequest,
  Play,
  Trash2,
  Unlock,
} from "lucide-react";
import type { ProjectTask } from "../../api/types";
import { routeHref } from "../../hooks/useHashRoute";
import { CiState } from "../CiState";
import type { useTaskActions } from "./useTaskActions";

export function TaskCard({
  task,
  specTitle,
  waitsFor,
  actions,
  onPublish,
}: {
  task: ProjectTask;
  specTitle?: string;
  /** Why it can't start yet. */
  waitsFor?: string;
  actions: ReturnType<typeof useTaskActions>;
  onPublish: () => void;
}) {
  const isBusy = actions.busy !== null;
  const isTodo = task.status === "todo";
  const buttons: ReactNode[] = [];
  if (isTodo && task.ready)
    buttons.push(
      <button
        key="start"
        className="btn btn--primary"
        type="button"
        disabled={isBusy}
        aria-label={`Start ${task.title}`}
        onClick={() => void actions.start(task)}
      >
        <Play size={14} aria-hidden />
        {actions.busy === task.id ? "Starting…" : "Start"}
      </button>,
    );
  if (isTodo && task.claimed_by)
    buttons.push(
      <button
        key="release"
        className="btn"
        type="button"
        disabled={isBusy}
        aria-label={`Release ${task.title}`}
        onClick={() => void actions.release(task)}
      >
        <Unlock size={14} aria-hidden /> Release
      </button>,
    );
  if (task.run_id)
    buttons.push(
      <a
        key="open"
        className="btn"
        href={routeHref.run(task.run_id)}
        aria-label={`Open task ${task.title}`}
      >
        Open task <ArrowRight size={14} aria-hidden />
      </a>,
    );
  if (task.pr_url)
    buttons.push(
      <a key="pr" className="btn" href={task.pr_url} target="_blank" rel="noreferrer">
        View pull request <ExternalLink size={14} aria-hidden />
      </a>,
    );
  // The pull request text is written from the spec, so a task without one has none.
  if (task.status === "done" && task.spec_id)
    buttons.push(
      <button
        key="publish"
        className="btn"
        type="button"
        aria-label={`${task.pr_url ? "Update pull request" : "Pull request"} for ${task.title}`}
        onClick={onPublish}
      >
        <GitPullRequest size={14} aria-hidden /> {task.pr_url ? "Update pull request" : "Pull request"}
      </button>,
    );
  if (task.worktree && task.status !== "in_progress")
    buttons.push(
      <button
        key="copy"
        className="btn btn--ghost"
        type="button"
        disabled={isBusy}
        aria-label={`Remove the working copy of ${task.title}`}
        onClick={() => void actions.removeCopy(task)}
      >
        <Trash2 size={14} aria-hidden /> Remove copy
      </button>,
    );

  return (
    <li className="task-card">
      <h4 dir="auto" className="task-card__title" data-task={task.id} tabIndex={-1}>{task.title}</h4>
      {specTitle && <p dir="auto" className="task-card__meta">{specTitle}</p>}
      {waitsFor && <p className="task-card__waits">{waitsFor}</p>}
      {task.ci && <CiState ci={task.ci} />}
      {(task.detail || task.branch || (task.tier && task.tier !== "default")) && (
        <details className="task-card__more">
          <summary>
            Details<span className="visually-hidden"> of {task.title}</span>
          </summary>
          {task.detail && <p dir="auto">{task.detail}</p>}
          {task.tier && task.tier !== "default" && (
            <p>
              Model tier: {task.tier}
              {task.tier_reason ? ` (${task.tier_reason})` : ""}
            </p>
          )}
          {task.branch && (
            <p className="mono">
              <GitBranch size={12} aria-label="Branch" /> {task.branch}
            </p>
          )}
        </details>
      )}
      {actions.failed?.id === task.id && (
        <p dir="auto" className="field__error" role="alert">
          {actions.failed.message}
        </p>
      )}
      {buttons.length > 0 && <div className="task-card__actions">{buttons}</div>}
    </li>
  );
}
