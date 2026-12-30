import type { Run, RunStatus } from "../api/types";

export const STATUS_LABEL: Record<RunStatus, string> = {
  running: "Running",
  awaiting_approval: "Needs approval",
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
};

/** A paused task keeps the status "failed" in the API, but it waits for you: say that instead. */
export function runState(run: Pick<Run, "status" | "paused">): { tone: string; label: string } {
  return run.paused
    ? { tone: "paused", label: "Paused" }
    : { tone: run.status, label: STATUS_LABEL[run.status] };
}

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

export function relativeTime(iso: string, now: number = Date.now()): string {
  const elapsed = now - new Date(iso).getTime();
  if (elapsed < MINUTE) return "just now";
  if (elapsed < HOUR) return `${Math.floor(elapsed / MINUTE)}m ago`;
  if (elapsed < DAY) return `${Math.floor(elapsed / HOUR)}h ago`;
  return new Date(iso).toLocaleDateString();
}

export function formatTokens(count: number): string {
  if (count < 1_000) return String(count);
  if (count < 1_000_000) return `${(count / 1_000).toFixed(count < 10_000 ? 1 : 0)}k`;
  return `${(count / 1_000_000).toFixed(1)}M`;
}

/** A connection and its model as one label. Many people name a connection after its model. */
export function modelLabel(name: string, model: string): string {
  const parts = [name.trim(), model.trim()].filter(Boolean);
  return parts[0]?.toLowerCase() === parts[1]?.toLowerCase() ? (parts[0] ?? "") : parts.join(" · ");
}

export function firstLine(text: string): string {
  return text.split("\n", 1)[0];
}

export function formatBytes(bytes: number): string {
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value >= 10 || unit === 0 ? 0 : 1)} ${units[unit]}`;
}

export function formatDuration(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)}s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ${Math.round(seconds % 60)}s`;
  return `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m`;
}
