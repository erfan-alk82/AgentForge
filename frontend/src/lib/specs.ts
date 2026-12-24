/** How a spec's status reads, and which badge colour it takes. */

export const SPEC_SELECTED_KEY = "specs.selected";

/** Badge tones are the run statuses the stylesheet already knows. */
type Tone = "awaiting_approval" | "running" | "completed" | undefined;

const STATUSES: Record<string, { label: string; tone: Tone }> = {
  clarifying: { label: "Waiting for your answers", tone: "awaiting_approval" },
  ready: { label: "No open questions", tone: "running" },
  prototyping: { label: "Prototype out for feedback", tone: "awaiting_approval" },
  drafted: { label: "Waiting for sign-off", tone: "awaiting_approval" },
  approved: { label: "Approved", tone: "completed" },
};

export function specStatus(status: string): { label: string; tone: Tone } {
  return STATUSES[status] ?? { label: status, tone: undefined };
}
