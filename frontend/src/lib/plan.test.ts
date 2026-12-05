import { describe, expect, it } from "vitest";
import type { RunEvent } from "../api/types";
import { saveDraft, takeDraft } from "./draft";
import { buildPlan } from "./plan";
import { buildTimeline } from "./timeline";

let seq = 0;
const ev = (type: string, data: Record<string, unknown> = {}): RunEvent => ({
  seq: ++seq,
  type,
  data,
  created_at: "2026-12-05T10:00:00+00:00",
});

const TEAM_EVENTS = [
  ev("agent.started", { agent: "planner", title: "Planning" }),
  ev("agent.finished", { agent: "planner", title: "Planning" }),
  ev("plan.created", { steps: [{ title: "Write", detail: "a.txt" }, { title: "Check" }], fallback: false }),
  ev("plan.step_started", { index: 0 }),
  ev("agent.started", { agent: "executor", title: "Step 1: Write" }),
  ev("tool.call", { call_id: "c1", tool: "write_file", arguments: { path: "a.txt" }, agent: "executor" }),
  ev("plan.step_completed", { index: 0, summary: "Wrote a.txt" }),
  ev("plan.step_started", { index: 1 }),
];

describe("buildPlan", () => {
  it("returns null for single-agent runs", () => {
    expect(buildPlan([ev("run.started"), ev("assistant.message", { text: "hi" })])).toBeNull();
  });

  it("tracks step progress and the active agent", () => {
    const plan = buildPlan(TEAM_EVENTS)!;

    expect(plan.steps.map((s) => s.status)).toEqual(["done", "active"]);
    expect(plan.steps[0].summary).toBe("Wrote a.txt");
    expect(plan.activeAgent).toEqual({ role: "executor", title: "Step 1: Write" });
  });

  it("collects review rounds", () => {
    const plan = buildPlan([
      ...TEAM_EVENTS,
      ev("review.completed", { verdict: "revise", summary: "Missing test", issues: ["add test"] }),
      ev("review.completed", { verdict: "approve", summary: "Good" }),
    ])!;

    expect(plan.reviews.map((r) => r.verdict)).toEqual(["revise", "approve"]);
    expect(plan.reviews[0].issues).toEqual(["add test"]);
  });
});

describe("buildTimeline (team)", () => {
  it("adds phase dividers and tags entries with their agent", () => {
    const entries = buildTimeline(TEAM_EVENTS);

    const phases = entries.filter((e) => e.kind === "phase").map((e) => e.kind === "phase" && e.agent);
    expect(phases).toEqual(["planner", "executor"]);
    const tool = entries.find((e) => e.kind === "tool");
    expect(tool?.kind === "tool" && tool.agent).toBe("executor");
  });
});

describe("buildTimeline (structured replies)", () => {
  it("hides plan and review JSON but keeps ordinary agent messages", () => {
    const entries = buildTimeline([
      ev("assistant.message", { agent: "planner", text: '```json\n{"steps": [{"title": "A"}]}\n```' }),
      ev("assistant.message", { agent: "planner", text: "Let me look at the workspace." }),
      ev("assistant.message", { agent: "reviewer", text: '{"verdict": "approve", "summary": "ok"}' }),
    ]);

    expect(entries.map((e) => e.kind === "message" && e.text)).toEqual(["Let me look at the workspace."]);
  });
});

describe("draft", () => {
  it("round-trips once and then clears", () => {
    saveDraft({ task: "again", mode: "team", workspacePath: "/ws" });

    expect(takeDraft()).toEqual({ task: "again", mode: "team", providerId: undefined, workspacePath: "/ws" });
    expect(takeDraft()).toBeNull();
  });
});
