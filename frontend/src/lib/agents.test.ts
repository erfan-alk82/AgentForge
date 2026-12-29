import { describe, expect, it } from "vitest";
import type { RunAgent, RunEvent } from "../api/types";
import { agentStates } from "./agents";

let seq = 0;
const ev = (type: string, data: Record<string, unknown> = {}): RunEvent => ({
  seq: ++seq,
  type,
  data,
  created_at: "2026-12-05T10:00:00+00:00",
});

const agent = (role: string, provider: string): RunAgent => ({
  role,
  agent_id: role,
  name: role,
  provider_id: provider,
  provider_name: provider,
  model: `${provider}-model`,
  node_id: null,
  job: "",
});

const TEAM = [agent("planner", "cheap"), agent("executor", "strong"), agent("reviewer", "strong")];

describe("agentStates", () => {
  it("tracks who is working, turns and per-agent tokens", () => {
    const states = agentStates(
      TEAM,
      [
        ev("agent.started", { agent: "planner", title: "Planning" }),
        ev("agent.finished", { agent: "planner", input_tokens: 100, output_tokens: 20 }),
        ev("agent.started", { agent: "executor", title: "Step 1" }),
        ev("agent.finished", { agent: "executor", input_tokens: 300, output_tokens: 40 }),
        ev("agent.started", { agent: "executor", title: "Step 2" }),
      ],
      true,
    );

    expect(states.map((s) => s.activity)).toEqual(["done", "working", "waiting"]);
    expect(states[1]).toMatchObject({ turns: 2, inputTokens: 300, currentTitle: "Step 2" });
    expect(states[0].provider_name).toBe("cheap");
  });

  it("marks a single agent done when the run ended", () => {
    const [single] = agentStates([agent("agent", "local")], [ev("run.started")], false);

    expect(single.activity).toBe("done");
  });

  it("keeps two workflow steps with the same agent apart", () => {
    const steps = [
      { ...agent("executor", "local"), node_id: "api", job: "Build the API" },
      { ...agent("executor", "local"), node_id: "docs", job: "Write docs" },
    ];

    const [api, docs] = agentStates(
      steps,
      [
        ev("agent.started", { agent: "executor", node: "api", title: "Build" }),
        ev("agent.finished", { agent: "executor", node: "api", input_tokens: 5, output_tokens: 1 }),
        ev("agent.started", { agent: "executor", node: "docs", title: "Docs" }),
      ],
      true,
    );

    expect([api.activity, api.inputTokens]).toEqual(["done", 5]);
    expect([docs.activity, docs.currentTitle]).toEqual(["working", "Docs"]);
  });

  it("does not call a failed agent done", () => {
    const roster = [{ role: "planner" }] as unknown as Parameters<typeof agentStates>[0];
    const events = [
      ev("agent.started", { agent: "planner" }),
      ev("agent.finished", { agent: "planner", failed: true }),
    ];
    expect(agentStates(roster, events, false)[0].activity).toBe("stopped");
  });
});
