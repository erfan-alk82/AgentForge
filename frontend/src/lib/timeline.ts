import type { RunEvent } from "../api/types";

export type ApprovalState = "pending" | "approved" | "rejected" | "expired";

export interface ToolEntry {
  kind: "tool";
  agent: string | null;
  key: string;
  callId: string;
  tool: string;
  args: Record<string, unknown>;
  requiresApproval: boolean;
  /** Allowed by the task's approval settings without asking. */
  autoApproved: boolean;
  /** Unified diff the server computed before asking for approval, if any. */
  preview: string | null;
  approval: { id: string; state: ApprovalState; reason: string | null } | null;
  result: { ok: boolean; rejected: boolean; output: string } | null;
}

export type EndStatus = "completed" | "failed" | "cancelled";

export type TimelineEntry =
  | { kind: "start"; key: string; workspace: string }
  | { kind: "message"; key: string; text: string; agent: string | null }
  | { kind: "phase"; key: string; agent: string; title: string }
  | { kind: "model"; key: string; agentName: string; model: string; reason: string }
  | { kind: "fallback"; key: string; agentName: string; from: string; model: string; reason: string; message: string }
  | { kind: "review"; key: string; verdict: "approve" | "revise"; summary: string; issues: string[] }
  | ToolEntry
  | { kind: "end"; key: string; status: EndStatus; text: string };

const str = (value: unknown): string => (typeof value === "string" ? value : "");

const END_EVENTS: Record<string, EndStatus> = {
  "run.completed": "completed",
  "run.failed": "failed",
  "run.cancelled": "cancelled",
};

const STRUCTURED_KEYS: Record<string, string> = { planner: '"steps"', reviewer: '"verdict"' };

function isStructuredReply(agent: string | null, text: string): boolean {
  const key = agent ? STRUCTURED_KEYS[agent] : undefined;
  return key !== undefined && text.includes("{") && text.includes(key);
}

/** Fold the raw event log into display entries; tool calls absorb their approval and result. */
export function buildTimeline(events: readonly RunEvent[]): TimelineEntry[] {
  const entries: TimelineEntry[] = [];
  const toolIndex = new Map<string, number>();
  const approvalToCall = new Map<string, string>();

  const updateTool = (callId: string, patch: Partial<ToolEntry>) => {
    const index = toolIndex.get(callId);
    if (index === undefined) return;
    entries[index] = { ...(entries[index] as ToolEntry), ...patch };
  };

  for (const { seq, type, data } of events) {
    const key = String(seq);
    if (type === "run.started") {
      entries.push({ kind: "start", key, workspace: str(data.workspace) });
    } else if (type === "assistant.message") {
      const agent = str(data.agent) || null;
      // The plan panel and review entries already present structured replies.
      if (!isStructuredReply(agent, str(data.text))) {
        entries.push({ kind: "message", key, text: str(data.text), agent });
      }
    } else if (type === "model.selected") {
      entries.push({
        kind: "model",
        key,
        agentName: str(data.agent_name),
        model: [str(data.provider_name), str(data.model)].filter(Boolean).join(" · "),
        reason: str(data.reason),
      });
    } else if (type === "provider.fallback") {
      entries.push({
        kind: "fallback",
        key,
        agentName: str(data.agent_name),
        from: str(data.from_provider),
        model: [str(data.provider_name), str(data.model)].filter(Boolean).join(" · "),
        reason: str(data.reason),
        message: str(data.message),
      });
    } else if (type === "agent.started") {
      entries.push({ kind: "phase", key, agent: str(data.agent), title: str(data.title) });
    } else if (type === "review.completed") {
      entries.push({
        kind: "review",
        key,
        verdict: data.verdict === "revise" ? "revise" : "approve",
        summary: str(data.summary),
        issues: Array.isArray(data.issues) ? data.issues.map(str).filter(Boolean) : [],
      });
    } else if (type === "tool.call") {
      const callId = str(data.call_id);
      toolIndex.set(callId, entries.length);
      entries.push({
        kind: "tool",
        key,
        callId,
        tool: str(data.tool),
        agent: str(data.agent) || null,
        args: (data.arguments as Record<string, unknown> | undefined) ?? {},
        requiresApproval: Boolean(data.requires_approval),
        autoApproved: Boolean(data.auto_approved),
        preview: str(data.preview) || null,
        approval: null,
        result: null,
      });
    } else if (type === "approval.requested") {
      const id = str(data.approval_id);
      approvalToCall.set(id, str(data.call_id));
      updateTool(str(data.call_id), { approval: { id, state: "pending", reason: null } });
    } else if (type === "approval.decided") {
      const id = str(data.approval_id);
      const state = data.approved ? "approved" : "rejected";
      updateTool(approvalToCall.get(id) ?? "", {
        approval: { id, state, reason: str(data.reason) || null },
      });
    } else if (type === "approval.expired") {
      const id = str(data.approval_id);
      updateTool(approvalToCall.get(id) ?? "", { approval: { id, state: "expired", reason: null } });
    } else if (type === "tool.result") {
      updateTool(str(data.call_id), {
        result: { ok: Boolean(data.ok), rejected: Boolean(data.rejected), output: str(data.output) },
      });
    } else if (type in END_EVENTS) {
      const text = str(data.result) || str(data.error);
      // The final summary is also the last agent message; show it once, in the result.
      const last = entries.at(-1);
      if (last?.kind === "message" && last.text === text) entries.pop();
      entries.push({ kind: "end", key, status: END_EVENTS[type], text });
    }
  }
  return entries.at(-1)?.kind === "end" ? entries.map(expirePending) : entries;
}

/** A finished run can never resolve an open gate, whatever events were missed. */
function expirePending(entry: TimelineEntry): TimelineEntry {
  if (entry.kind !== "tool" || entry.approval?.state !== "pending") return entry;
  return { ...entry, approval: { ...entry.approval, state: "expired" } };
}

export interface TokenUsage {
  input: number;
  output: number;
}

/** Latest running token totals from the event stream (live while the run is active). */
export function latestUsage(events: readonly RunEvent[]): TokenUsage | null {
  for (let index = events.length - 1; index >= 0; index -= 1) {
    const { type, data } = events[index];
    if (type === "usage.updated") {
      return { input: Number(data.input_tokens) || 0, output: Number(data.output_tokens) || 0 };
    }
  }
  return null;
}

export function findPendingApproval(entries: readonly TimelineEntry[]): ToolEntry | null {
  for (const entry of entries) {
    if (entry.kind === "tool" && entry.approval?.state === "pending") return entry;
  }
  return null;
}
