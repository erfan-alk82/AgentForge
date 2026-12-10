import type { ModelRequirements } from "../api/types";

export const NO_REQUIREMENTS: ModelRequirements = {
  tool_calling: false,
  min_context: null,
  max_input_price: null,
  local_only: false,
};

/** Defaults when the user switches an agent to "pick by requirements". */
export const STARTER_REQUIREMENTS: ModelRequirements = { ...NO_REQUIREMENTS, tool_calling: true };

export const CONTEXT_CHOICES: { value: number | null; label: string }[] = [
  { value: null, label: "Any size" },
  { value: 32_000, label: "32K tokens or more" },
  { value: 128_000, label: "128K tokens or more" },
  { value: 200_000, label: "200K tokens or more" },
  { value: 1_000_000, label: "1M tokens or more" },
];

export function hasRequirements(req: ModelRequirements | undefined): boolean {
  if (!req) return false;
  return req.tool_calling || req.local_only || req.min_context !== null || req.max_input_price !== null;
}

/** Price field text → number or null; undefined when the text is not a valid price. */
export function parsePrice(text: string): number | null | undefined {
  const trimmed = text.trim();
  if (!trimmed) return null;
  const value = Number(trimmed);
  return Number.isFinite(value) && value >= 0 && value <= 1000 ? value : undefined;
}
