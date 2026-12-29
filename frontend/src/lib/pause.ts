import type { Run } from "../api/types";

const REASONS: Record<string, string> = {
  provider_quota: "The provider’s quota is used up",
  provider_rate_limited: "The provider is rate limiting",
  provider_auth: "The provider refused the sign-in",
  provider_billing: "The provider account needs credit",
  provider_timeout: "The provider timed out",
  provider_unreachable: "The provider can’t be reached",
  provider_circuit_open: "The provider keeps failing",
  provider_http_error: "The provider has an outage",
  budget_exceeded: "A budget is used up",
  step_limit: "The step limit was reached",
  paused_by_person: "Paused by hand",
};

export function pauseReason(paused: NonNullable<Run["paused"]>): string {
  const reason = REASONS[paused.reason] ?? "Waiting";
  if (!paused.until) return reason;
  return `${reason}; expected back ${new Date(paused.until).toLocaleString()}`;
}
