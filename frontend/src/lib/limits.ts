import type { ProviderLimits, ProviderUsage } from "../api/types";

export type LimitKey = keyof ProviderLimits;

/** Form text per limit; "" means no limit. */
export type LimitsDraft = Record<LimitKey, string>;

export const LIMIT_FIELDS: { key: LimitKey; label: string; hint: string; whole: boolean }[] = [
  { key: "requests_per_minute", label: "Requests per minute", hint: "Calls wait for a free slot.", whole: true },
  { key: "tokens_per_day", label: "Tokens per day", hint: "Input + output, UTC day.", whole: true },
  { key: "cost_per_day", label: "Cost per day ($)", hint: "Needs the model's prices.", whole: false },
  { key: "tokens_per_run", label: "Tokens per task", hint: "Input + output in one task.", whole: true },
  { key: "cost_per_run", label: "Cost per task ($)", hint: "Needs the model's prices.", whole: false },
];

export const EMPTY_LIMITS: LimitsDraft = {
  requests_per_minute: "",
  tokens_per_day: "",
  cost_per_day: "",
  tokens_per_run: "",
  cost_per_run: "",
};

export function toLimitsDraft(saved: ProviderLimits | undefined): LimitsDraft {
  if (!saved) return EMPTY_LIMITS;
  const text = (v: number | null | undefined) => (v === null || v === undefined ? "" : String(v));
  return {
    requests_per_minute: text(saved.requests_per_minute),
    tokens_per_day: text(saved.tokens_per_day),
    cost_per_day: text(saved.cost_per_day),
    tokens_per_run: text(saved.tokens_per_run),
    cost_per_run: text(saved.cost_per_run),
  };
}

/** The draft as API values, or an error message naming the first bad field. */
export function parseLimits(draft: LimitsDraft): ProviderLimits | string {
  const limits = {} as ProviderLimits;
  for (const { key, label, whole } of LIMIT_FIELDS) {
    const text = draft[key].trim();
    if (!text) {
      limits[key] = null;
      continue;
    }
    const value = Number(text);
    if (!Number.isFinite(value) || value <= 0 || (whole && !Number.isInteger(value))) {
      return `${label}: enter ${whole ? "a whole number" : "an amount"} above 0, or leave it empty.`;
    }
    limits[key] = value;
  }
  return limits;
}

export function hasLimits(limits: ProviderLimits | undefined): boolean {
  return Boolean(limits && Object.values(limits).some((v) => v !== null && v !== undefined));
}

export interface Meter {
  label: string;
  used: number;
  limit: number;
  /** 0–1, capped. */
  share: number;
  unit: "tokens" | "USD";
}

/** Today's usage against each daily budget that is set. */
export function dailyMeters(limits: ProviderLimits, today: ProviderUsage): Meter[] {
  const meters: Meter[] = [];
  const tokens = today.input_tokens + today.output_tokens;
  if (limits.tokens_per_day) {
    meters.push({
      label: "Tokens today",
      used: tokens,
      limit: limits.tokens_per_day,
      share: Math.min(1, tokens / limits.tokens_per_day),
      unit: "tokens",
    });
  }
  if (limits.cost_per_day) {
    meters.push({
      label: "Cost today",
      used: today.cost,
      limit: limits.cost_per_day,
      share: Math.min(1, today.cost / limits.cost_per_day),
      unit: "USD",
    });
  }
  return meters;
}

/** Short text for a provider's limits, e.g. "4,000 tokens/day · 30 req/min"; "" when none. */
export function limitsSummary(limits: ProviderLimits | undefined): string {
  if (!limits) return "";
  const count = (n: number) => n.toLocaleString("en-US");
  const parts = [
    limits.tokens_per_day ? `${count(limits.tokens_per_day)} tokens/day` : "",
    limits.cost_per_day ? `$${limits.cost_per_day}/day` : "",
    limits.tokens_per_run ? `${count(limits.tokens_per_run)} tokens/task` : "",
    limits.cost_per_run ? `$${limits.cost_per_run}/task` : "",
    limits.requests_per_minute ? `${limits.requests_per_minute} req/min` : "",
  ];
  return parts.filter((part) => part !== "").join(" · ");
}

export function formatAmount(value: number, unit: Meter["unit"]): string {
  if (unit === "USD") return `$${value < 1 ? value.toFixed(3) : value.toFixed(2)}`;
  return value.toLocaleString("en-US");
}
