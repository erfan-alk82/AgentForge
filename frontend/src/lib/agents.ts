import type { RunAgent, RunEvent } from "../api/types";

export type AgentActivity = "waiting" | "working" | "done" | "stopped";

export interface AgentState extends RunAgent {
  activity: AgentActivity;
  /** How many times this agent was started (e.g. executor once per step). */
  turns: number;
  inputTokens: number;
  outputTokens: number;
  currentTitle: string | null;
}

/** The key events and roster entries share: the workflow step, else the role. */
export const agentKey = (agent: { node_id?: string | null; role: string }): string =>
  agent.node_id ?? agent.role;

/** Combine a run's agent roster with its events into per-agent live state. */
export function agentStates(
  roster: readonly RunAgent[],
  events: readonly RunEvent[],
  isRunActive: boolean,
): AgentState[] {
  const states = new Map<string, AgentState>(
    roster.map((agent) => [
      agentKey(agent),
      {
        ...agent,
        activity: "waiting",
        turns: 0,
        inputTokens: 0,
        outputTokens: 0,
        currentTitle: null,
      },
    ]),
  );
  for (const { type, data } of events) {
    const key = typeof data.node === "string" ? data.node : data.agent;
    const state = typeof key === "string" ? states.get(key) : undefined;
    if (!state) continue;
    if (type === "agent.started") {
      state.activity = "working";
      state.turns += 1;
      state.currentTitle = typeof data.title === "string" ? data.title : null;
    } else if (type === "agent.finished") {
      state.activity = data.failed ? "stopped" : "done";
      state.currentTitle = null;
      state.inputTokens += Number(data.input_tokens) || 0;
      state.outputTokens += Number(data.output_tokens) || 0;
    }
  }
  // Single-agent runs emit no agent events: derive activity from the run itself.
  const single = roster.length === 1 && roster[0].role === "agent" ? states.get("agent") : null;
  if (single) {
    single.activity = isRunActive ? "working" : events.length ? "done" : "waiting";
    single.turns = events.length ? 1 : 0;
  }
  if (!isRunActive) {
    for (const state of states.values()) {
      // Still working when the run ended: it was interrupted, not finished.
      if (state.activity === "working") state.activity = "stopped";
    }
  }
  return [...states.values()];
}
