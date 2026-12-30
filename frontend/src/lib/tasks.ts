/** Where a project task stands, in the order work moves across the board. */
import type { ProjectTask } from "../api/types";

export type TaskColumn = "ready" | "in_progress" | "waiting" | "done";

export const TASK_COLUMNS: { id: TaskColumn; title: string; empty: string }[] = [
  { id: "ready", title: "Ready", empty: "Nothing can start right now." },
  { id: "in_progress", title: "In progress", empty: "Nothing is being worked on." },
  { id: "waiting", title: "Waiting", empty: "Nothing is held or blocked." },
  { id: "done", title: "Done", empty: "Nothing is done yet." },
];

export function taskColumn(task: ProjectTask): TaskColumn {
  if (task.status !== "todo") return task.status;
  return task.ready ? "ready" : "waiting";
}

/** A task that waits is either held by somebody or blocked by other tasks. */
export function taskState(task: ProjectTask): { label: string; tone?: string } {
  if (task.status === "done") return { label: "Done", tone: "completed" };
  if (task.status === "in_progress") return { label: "In progress", tone: "running" };
  if (task.ready) return { label: "Ready" };
  return task.claimed_by ? { label: "Held", tone: "awaiting_approval" } : { label: "Blocked" };
}
