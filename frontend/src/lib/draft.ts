import type { IssueRef, RunMode } from "../api/types";

/** A task to prefill in the composer ("Run again"). Per-browser convenience only. */
export interface Draft {
  task: string;
  mode: RunMode;
  providerId?: string;
  workspacePath?: string;
  issues?: IssueRef[];
}

const KEY = "agentforge.draft";

export function saveDraft(draft: Draft): void {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(draft));
  } catch {
    // Storage can be unavailable (private mode, blocked); the draft is optional.
  }
}

/** Read and clear the pending draft. */
export function takeDraft(): Draft | null {
  try {
    const raw = sessionStorage.getItem(KEY);
    sessionStorage.removeItem(KEY);
    if (!raw) return null;
    const value = JSON.parse(raw) as Partial<Draft>;
    if (typeof value.task !== "string") return null;
    return {
      task: value.task,
      mode: value.mode === "team" ? "team" : "single",
      providerId: typeof value.providerId === "string" ? value.providerId : undefined,
      workspacePath: typeof value.workspacePath === "string" ? value.workspacePath : undefined,
      issues: Array.isArray(value.issues) ? value.issues : undefined,
    };
  } catch {
    return null;
  }
}
