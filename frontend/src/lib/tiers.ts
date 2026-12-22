import type { TierName } from "../api/types";

export const TIERS: ReadonlyArray<{ value: TierName; label: string }> = [
  { value: "local", label: "Local only" },
  { value: "economy", label: "Low cost" },
  { value: "mid", label: "Mid: tool use" },
  { value: "strong", label: "Top: large context, tool use" },
];
