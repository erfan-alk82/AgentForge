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
