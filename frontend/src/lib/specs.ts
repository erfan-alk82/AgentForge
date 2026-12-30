/** How a spec's status reads, which step it is at, and how to open one from another page. */
import type { Spec } from "../api/types";
import { writeKept } from "./persist";

export const SPEC_SELECTED_KEY = "specs.selected";
export const SPEC_TAB_KEY = "specs.tab";
export type SpecTab = "specs" | "tasks";

/** Open the Specs page on the whole task board. */
export function showTaskBoard(): void {
  writeKept(SPEC_TAB_KEY, "tasks");
  writeKept("specs.board", "");
}

/** Open the Specs page on one spec. */
export function showSpec(id: string): void {
  writeKept(SPEC_TAB_KEY, "specs");
  writeKept(SPEC_SELECTED_KEY, id);
}

/** Badge tones are the run statuses the stylesheet already knows. */
type Tone = "awaiting_approval" | "running" | "completed" | undefined;

export const SPEC_STEPS = ["Questions", "Spec and plan", "Sign-off", "Build"] as const;

const STATUSES: Record<string, { label: string; tone: Tone; step: number }> = {
  clarifying: { label: "Waiting for your answers", tone: "awaiting_approval", step: 0 },
  ready: { label: "Ready to write", tone: "running", step: 1 },
  prototyping: { label: "Prototype out for feedback", tone: "awaiting_approval", step: 1 },
  drafted: { label: "Waiting for sign-off", tone: "awaiting_approval", step: 2 },
  approved: { label: "Approved", tone: "completed", step: 3 },
};

export function specStatus(status: string): { label: string; tone: Tone; step: number } {
  return STATUSES[status] ?? { label: status, tone: undefined, step: 0 };
}

/** The questions a person still has to answer. */
export function openRound(spec: Spec) {
  return spec.status === "clarifying" ? spec.rounds[spec.rounds.length - 1] : undefined;
}

/** Make the Specs page show this spec when it opens. */
export function rememberSpec(id: string): void {
  writeKept(SPEC_SELECTED_KEY, id);
  writeKept<SpecTab>(SPEC_TAB_KEY, "specs");
}
