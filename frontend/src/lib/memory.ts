import type { MemoryKind, MemoryLinkKind, MemorySource, MemoryStatus } from "../api/types";

export const MEMORY_KINDS: { value: MemoryKind; label: string; hint: string }[] = [
  { value: "decision", label: "Decision", hint: "What was decided, why, and what was rejected" },
  { value: "mistake", label: "Mistake", hint: "An error, its cause and the fix" },
  { value: "file", label: "File", hint: "An important file or document and what it is for" },
  { value: "goal", label: "Goal", hint: "A project goal or open piece of work" },
  { value: "experience", label: "Experience", hint: "What worked before: approach, timing, cost" },
  { value: "fact", label: "Fact", hint: "Anything else worth knowing" },
];

export const KIND_LABEL = Object.fromEntries(
  MEMORY_KINDS.map((k) => [k.value, k.label]),
) as Record<MemoryKind, string>;

export const STATUS_LABEL: Record<MemoryStatus, string> = {
  active: "Active",
  proposed: "Waiting for you",
  disputed: "Disputed",
  superseded: "Replaced",
  deleted: "Deleted",
};

export const LINK_KINDS: { value: MemoryLinkKind; label: string }[] = [
  { value: "relates_to", label: "relates to" },
  { value: "depends_on", label: "depends on" },
  { value: "blocks", label: "blocks" },
  { value: "continues", label: "continues" },
  { value: "decided_by", label: "was decided because of" },
  { value: "contradicts", label: "contradicts" },
  { value: "supersedes", label: "replaces" },
];

export const LINK_LABEL = Object.fromEntries(
  LINK_KINDS.map((k) => [k.value, k.label]),
) as Record<MemoryLinkKind, string>;

export const MAX_TITLE = 200;
export const MAX_BODY = 2000;
export const MAX_PATHS = 10;

/** Where an item came from, as one short phrase. */
export function sourceLabel(source: MemorySource): string {
  if (source.type === "user") return "You";
  const who = source.agent ?? (source.type === "agent" ? "An agent" : source.type);
  return source.ref ? `${who} · ${source.ref}` : who;
}

export function confidenceLabel(confidence: number): string {
  if (confidence >= 0.85) return "Sure";
  if (confidence >= 0.5) return "Fairly sure";
  return "Unsure";
}

/** Paths typed one per line or comma-separated, trimmed and de-duplicated. */
export function parsePaths(text: string): string[] {
  const paths = text
    .split(/[\n,]/)
    .map((p) => p.trim())
    .filter(Boolean);
  return [...new Set(paths)];
}

/** Mirrors the server's path rules, for feedback before saving. */
export function pathProblem(path: string): string | null {
  const normal = path.replace(/\\/g, "/");
  if (normal.startsWith("/") || /^[a-zA-Z]:/.test(normal)) {
    return `“${path}” must be relative to the workspace.`;
  }
  if (normal.split("/").includes("..")) return `“${path}” can't point outside the workspace.`;
  return null;
}
