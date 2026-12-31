import { describe, expect, it } from "vitest";
import type { RunEvent } from "../api/types";
import { buildTimeline, findPendingApproval, latestUsage } from "./timeline";

let seq = 0;
const ev = (type: string, data: Record<string, unknown> = {}): RunEvent => ({
  seq: ++seq,
  type,
  data,
  created_at: "2026-12-05T10:00:00+00:00",
});

describe("buildTimeline", () => {
  it("distinguishes a recoverable pause from an ordinary failure", () => {
    const entries = buildTimeline([
      ev("run.failed", { paused: { reason: "provider_quota" }, error: "Quota reached" }),
      ev("run.resumed"),
      ev("run.failed", { error: "Internal error" }),
    ]);
    expect(entries[0]).toMatchObject({ kind: "end", status: "paused" });
    expect(entries[2]).toMatchObject({ kind: "end", status: "failed" });
  });
  it("keeps decisions and reasons on the right node when call IDs collide", () => {
    const entries = buildTimeline([
      ev("tool.call", { node: "a", call_id: "1", approval_reason: "Protected file" }),
      ev("tool.call", { node: "b", call_id: "1", approval_reason: "Manual review" }),
      ev("approval.requested", { node: "a", call_id: "1", approval_id: "x" }),
      ev("approval.requested", { node: "b", call_id: "1", approval_id: "y" }),
      ev("approval.decided", { approval_id: "x", approved: true }),
      ev("tool.result", { node: "a", call_id: "1", ok: true, output: "done" }),
    ]);
    expect(entries[0]).toMatchObject({
      approvalReason: "Protected file", approval: { state: "approved" }, result: { ok: true },
    });
    expect(entries[1]).toMatchObject({
      approvalReason: "Manual review", approval: { state: "pending" }, result: null,
    });
  });

  it("folds approval and result into the matching tool call", () => {
    const entries = buildTimeline([
      ev("run.started", { workspace: "/ws" }),
      ev("tool.call", { call_id: "c1", tool: "write_file", arguments: { path: "a.txt" }, requires_approval: true }),
      ev("approval.requested", { approval_id: "ap1", call_id: "c1" }),
      ev("approval.decided", { approval_id: "ap1", approved: true, reason: null }),
      ev("tool.result", { call_id: "c1", ok: true, rejected: false, output: "Created a.txt" }),
      ev("run.completed", { result: "All done" }),
    ]);

    expect(entries.map((e) => e.kind)).toEqual(["start", "tool", "end"]);
    const tool = entries[1];
    expect(tool.kind === "tool" && tool.approval?.state).toBe("approved");
    expect(tool.kind === "tool" && tool.result?.output).toBe("Created a.txt");
    expect(entries[2]).toMatchObject({ status: "completed", text: "All done" });
  });

  it("keeps each parallel branch's agent name on its tool calls", () => {
    const entries = buildTimeline([
      ev("tool.call", { call_id: "a", tool: "write_file", agent: "executor", agent_name: "Coder" }),
      ev("tool.call", { call_id: "b", tool: "write_file", agent: "executor", agent_name: "Coder 2" }),
      ev("approval.requested", { approval_id: "pa", call_id: "a", agent_name: "Coder" }),
      ev("approval.requested", { approval_id: "pb", call_id: "b", agent_name: "Coder 2" }),
    ]);

    const tools = entries.filter((e) => e.kind === "tool");
    expect(tools.map((t) => t.kind === "tool" && [t.agentName, t.approval?.state])).toEqual([
      ["Coder", "pending"],
      ["Coder 2", "pending"],
    ]);
  });

  it("shows a resume after a restart, after the interruption", () => {
    const entries = buildTimeline([
      ev("run.started", { workspace: "/ws" }),
      ev("run.interrupted", { reason: "server_shutdown" }),
      ev("run.failed", { error: "Interrupted by server restart." }),
      ev("run.resumed", { completed_nodes: ["planner", "executor"] }),
      ev("run.completed", { result: "Done" }),
    ]);

    expect(entries.map((e) => e.kind)).toEqual(["start", "end", "resumed", "end"]);
    expect(entries[2]).toMatchObject({ kind: "resumed", kept: 2 });
    expect(entries[3]).toMatchObject({ status: "completed" });
  });

  it("reports the pending approval until it is decided", () => {
    const events = [
      ev("tool.call", { call_id: "c2", tool: "run_command", arguments: { command: "ls" } }),
      ev("approval.requested", { approval_id: "ap2", call_id: "c2" }),
    ];

    expect(findPendingApproval(buildTimeline(events))?.approval?.id).toBe("ap2");

    const decided = [...events, ev("approval.decided", { approval_id: "ap2", approved: false, reason: "no" })];
    expect(findPendingApproval(buildTimeline(decided))).toBeNull();
  });

  it("closes an open gate when the run ends", () => {
    const entries = buildTimeline([
      ev("tool.call", { call_id: "c3", tool: "write_file", arguments: {} }),
      ev("approval.requested", { approval_id: "ap3", call_id: "c3" }),
      ev("run.cancelled"),
    ]);

    expect(findPendingApproval(entries)).toBeNull();
    expect(entries[0].kind === "tool" && entries[0].approval?.state).toBe("expired");
  });

  it("shows the final summary once", () => {
    const entries = buildTimeline([ev("assistant.message", { text: "Done!" }), ev("run.completed", { result: "Done!" })]);

    expect(entries.map((e) => e.kind)).toEqual(["end"]);
  });

  it("surfaces the error text of a failed run", () => {
    const [entry] = buildTimeline([ev("run.failed", { error: "Authentication failed (401)." })]);

    expect(entry).toMatchObject({ kind: "end", status: "failed", text: "Authentication failed (401)." });
  });

  it("explains a switch to the fallback provider", () => {
    const [entry] = buildTimeline([
      ev("provider.fallback", {
        agent_name: "Agent",
        from_provider: "Gemini free",
        provider_name: "Ollama",
        model: "llama3",
        reason: "quota used up: GenerateRequestsPerDayPerProjectPerModel-FreeTier",
        message: "Quota used up (429).",
      }),
    ]);

    expect(entry).toMatchObject({
      kind: "fallback",
      agentName: "Agent",
      from: "Gemini free",
      model: "Ollama · llama3",
      reason: "quota used up: GenerateRequestsPerDayPerProjectPerModel-FreeTier",
    });
  });

  it("shows why work was retried and moved to a higher tier", () => {
    const rung = { agent_name: "Coder", provider_name: "Ollama", model: "llama3", reason: "The test command failed" };

    const entries = buildTimeline([
      ev("escalation.retry", { ...rung, tier: "economy" }),
      ev("model.escalated", { ...rung, tier: "mid", from_tier: "economy" }),
    ]);

    expect(entries).toMatchObject([
      { kind: "escalation", tier: "economy", from: null, reason: "The test command failed" },
      { kind: "escalation", tier: "mid", from: "economy", model: "Ollama · llama3" },
    ]);
  });

  it("says when older history was compacted", () => {
    const [entry] = buildTimeline([
      ev("context.compacted", { agent_name: "Agent", messages: 6, summarised: true }),
    ]);

    expect(entry).toMatchObject({
      kind: "compacted",
      agentName: "Agent",
      messages: 6,
      summarised: true,
    });
  });

  it("shows which model reviews and what a spec task checks", () => {
    const entries = buildTimeline([
      ev("review.model", {
        agent_name: "Reviewer",
        provider_name: "Ollama",
        model: "llama3",
        message: "A different model from the one that did the work.",
      }),
      ev("acceptance.notice", { message: "2 acceptance test file(s) are protected." }),
    ]);

    expect(entries).toMatchObject([
      { kind: "notice", agentName: "Reviewer", model: "Ollama · llama3" },
      { kind: "notice", model: null },
    ]);
  });

  it("reports the latest running token totals", () => {
    const events = [
      ev("usage.updated", { input_tokens: 100, output_tokens: 10 }),
      ev("tool.call", { call_id: "c9", tool: "read_file", arguments: {} }),
      ev("usage.updated", { input_tokens: 250, output_tokens: 40 }),
    ];

    expect(latestUsage(events)).toEqual({ input: 250, output: 40 });
    expect(latestUsage([])).toBeNull();
  });
});
