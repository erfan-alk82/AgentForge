import { useState } from "react";
import { api, ApiError, errorMessage } from "../../api/client";
import type { ProjectTask } from "../../api/types";
import { confirmAction } from "../../lib/confirm";
import { toast } from "../../lib/toast";

const WORK_AT_RISK = ["worktree_uncommitted", "worktree_unpushed"];

/** What can be done with a project task, one at a time, with the error kept at its card. */
export function useTaskActions(reload: () => Promise<void>) {
  const [failed, setFailed] = useState<{ id: string; message: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const act = async (id: string, action: () => Promise<unknown>, done: string) => {
    setFailed(null);
    setBusy(id);
    try {
      await action();
      toast(done);
    } catch (err) {
      setFailed({ id, message: errorMessage(err) });
    } finally {
      await reload();
      setBusy(null);
      // The card may have moved to another column, and its button with it.
      window.requestAnimationFrame(() => {
        if (document.activeElement === document.body)
          document.querySelector<HTMLElement>(`[data-task="${id}"]`)?.focus();
      });
    }
  };

  const start = (task: ProjectTask) => act(task.id, () => api.startTask(task.id), "Task started");

  const release = async (task: ProjectTask) => {
    const confirmed = await confirmAction({
      message: `Release “${task.title}”? ${task.claimed_by} no longer holds it, and someone else can start it.`,
      confirmLabel: "Release task",
    });
    if (confirmed) await act(task.id, () => api.releaseTask(task.id), "Task released");
  };

  // The server refuses to lose work; only then is the person asked to allow exactly that.
  const removeWorktree = async (id: string) => {
    try {
      await api.removeWorktree(id, false);
    } catch (err) {
      if (!(err instanceof ApiError) || !WORK_AT_RISK.includes(err.code)) throw err;
      const discard = await confirmAction({
        message: `${err.message} Delete it anyway? This work can't be recovered.`,
        confirmLabel: "Delete the work",
        tone: "danger",
      });
      if (!discard) throw err;
      await api.removeWorktree(id, true);
    }
  };

  const removeCopy = async (task: ProjectTask) => {
    const confirmed = await confirmAction({
      message: `Remove the working copy of “${task.title}”? Committed and pushed work is kept.`,
      confirmLabel: "Remove copy",
    });
    if (confirmed) await act(task.id, () => removeWorktree(task.id), "Working copy removed");
  };

  return { busy, failed, start, release, removeCopy };
}
