import type { RunEvent } from "../api/types";

export type StepStatus = "pending" | "active" | "done";
export type AgentRole = "planner" | "executor" | "reviewer";

export interface PlanStepView {
  title: string;
  detail: string;
  status: StepStatus;
  summary: string | null;
}

export interface ReviewView {
  verdict: "approve" | "revise";
  summary: string;
  issues: string[];
}

export interface PlanView {
  steps: PlanStepView[];
  isFallback: boolean;
  reviews: ReviewView[];
  /** The agent currently working, if the run is still going. */
  activeAgent: { role: AgentRole; title: string } | null;
}

const str = (value: unknown): string => (typeof value === "string" ? value : "");

function asRole(value: unknown): AgentRole | null {
  return value === "planner" || value === "executor" || value === "reviewer" ? value : null;
}

/** Fold team events into the plan panel's state. Returns null for single-agent runs. */
export function buildPlan(events: readonly RunEvent[]): PlanView | null {
  // Typed via `as` so TypeScript does not narrow these to `null` inside the loop.
  let view = null as PlanView | null;
  let active = null as PlanView["activeAgent"];

  for (const { type, data } of events) {
    if (type === "agent.started") {
      const role = asRole(data.agent);
      active = role ? { role, title: str(data.title) } : null;
    } else if (type === "agent.finished") {
      active = null;
    } else if (type === "plan.created" && Array.isArray(data.steps)) {
      const steps = (data.steps as Record<string, unknown>[]).map((step) => ({
        title: str(step.title),
        detail: str(step.detail),
        status: "pending" as StepStatus,
        summary: null,
      }));
      view = { steps, isFallback: Boolean(data.fallback), reviews: [], activeAgent: null };
    } else if (view && (type === "plan.step_started" || type === "plan.step_completed")) {
      const index = Number(data.index);
      const isDone = type === "plan.step_completed";
      view = {
        ...view,
        steps: view.steps.map((step, i) =>
          i === index
            ? { ...step, status: isDone ? "done" : "active", summary: isDone ? str(data.summary) : null }
            : step,
        ),
      };
    } else if (view && type === "review.completed") {
      const review: ReviewView = {
        verdict: data.verdict === "revise" ? "revise" : "approve",
        summary: str(data.summary),
        issues: Array.isArray(data.issues) ? data.issues.map(str).filter(Boolean) : [],
      };
      view = { ...view, reviews: [...view.reviews, review] };
    }
  }
  return view ? { ...view, activeAgent: active } : null;
}

export const ROLE_LABEL: Record<AgentRole, string> = {
  planner: "Planner",
  executor: "Executor",
  reviewer: "Reviewer",
};
