import type { RunEvent } from "../api/types";
import { modelLabel } from "./format";

export type ApprovalState = "pending" | "approved" | "rejected" | "expired";

export interface ToolEntry {
  kind: "tool";
  agent: string | null;
  /** The acting agent's name; parallel workflow branches interleave their calls. */
  agentName: string | null;
  key: string;
  callId: string;
  tool: string;
  args: Record<string, unknown>;
  requiresApproval: boolean;
  approvalReason?: string;
  /** Allowed by the task's approval settings without asking. */
  autoApproved: boolean;
  /** Unified diff the server computed before asking for approval, if any. */
  preview: string | null;
  /** Recorded decisions about the file this call changes (it always asks then). */
  decisions: Decision[];
  /** Past trouble with the file this call changes, from project memory. */
  warnings: string[];
  approval: { id: string; state: ApprovalState; reason: string | null } | null;
  result: { ok: boolean; rejected: boolean; output: string } | null;
}

export interface Decision {
  id: string;
  title: string;
  body: string;
}

export type EndStatus = "completed" | "failed" | "cancelled" | "paused";

export interface MemoryRef {
  id: string;
  title: string;
  kind: string;
  reason: string;
}

/** Memory the agents were given (recall) or recorded (write); see backend memory/. */
export type MemoryEntry =
  | { kind: "memory"; key: string; action: "recalled"; agentName: string | null; query: string | null; items: MemoryRef[] }
  | {
      kind: "memory";
      key: string;
      action: "written";
      agentName: string | null;
      item: MemoryRef & { status: string };
      reasons: string[];
    }
  | { kind: "memory"; key: string; action: "failed"; agentName: string | null; message: string };

/** Agent tools whose activity the memory entries already show. */
const MEMORY_TOOLS = new Set(["remember", "recall"]);

export type TimelineEntry =
  | { kind: "start"; key: string; workspace: string }
  /** A team task continued after a restart; `kept` counts the steps it did not redo. */
  | { kind: "resumed"; key: string; kept: number; model: string }
  | { kind: "message"; key: string; text: string; agent: string | null }
  | { kind: "phase"; key: string; agent: string; title: string }
  | { kind: "model"; key: string; agentName: string; model: string; reason: string }
  | { kind: "fallback"; key: string; agentName: string; from: string; model: string; reason: string; message: string }
  /** A failed check on a tiered agent: tried again on the same model, or moved up (`from`). */
  | { kind: "escalation"; key: string; agentName: string; tier: string; from: string | null; model: string; reason: string }
  /** Older history was taken out of an agent's requests to fit the context window. */
  | { kind: "compacted"; key: string; agentName: string; messages: number; summarised: boolean }
  /** What a spec task checks, and which model reviews it. */
  | { kind: "notice"; key: string; agentName: string | null; model: string | null; message: string }
  | { kind: "review"; key: string; verdict: "approve" | "revise"; summary: string; issues: string[] }
  | ToolEntry
  | MemoryEntry
  | { kind: "end"; key: string; status: EndStatus; text: string };

const str = (value: unknown): string => (typeof value === "string" ? value : "");

function decisionsOf(value: unknown): Decision[] {
  if (!Array.isArray(value)) return [];
  return value.map((raw) => {
    const item = (raw ?? {}) as Record<string, unknown>;
    return { id: str(item.id), title: str(item.title), body: str(item.body) };
  });
}

function memoryRefs(value: unknown): MemoryRef[] {
  if (!Array.isArray(value)) return [];
  return value.map((raw) => {
    const item = (raw ?? {}) as Record<string, unknown>;
    return { id: str(item.id), title: str(item.title), kind: str(item.kind), reason: str(item.reason) };
  });
}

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
  const approvalToCall = new Map<string, number>();
  const memoryCalls = new Map<string, string | null>();

  const updateTool = (index: number | undefined, patch: Partial<ToolEntry>) => {
    if (index === undefined) return;
    entries[index] = { ...(entries[index] as ToolEntry), ...patch };
  };

  for (const { seq, type, data } of events) {
    const key = String(seq);
    // Parallel agents may reuse a provider call ID. Older events may omit the node.
    const callKey = JSON.stringify([str(data.node), str(data.call_id)]);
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
        model: modelLabel(str(data.provider_name), str(data.model)),
        reason: str(data.reason),
      });
    } else if (type === "provider.fallback") {
      entries.push({
        kind: "fallback",
        key,
        agentName: str(data.agent_name),
        from: str(data.from_provider),
        model: modelLabel(str(data.provider_name), str(data.model)),
        reason: str(data.reason),
        message: str(data.message),
      });
    } else if (type === "escalation.retry" || type === "model.escalated") {
      entries.push({
        kind: "escalation",
        key,
        agentName: str(data.agent_name),
        tier: str(data.tier),
        from: type === "model.escalated" ? str(data.from_tier) : null,
        model: modelLabel(str(data.provider_name), str(data.model)),
        reason: str(data.reason),
      });
    } else if (type === "context.compacted") {
      entries.push({
        kind: "compacted",
        key,
        agentName: str(data.agent_name),
        messages: typeof data.messages === "number" ? data.messages : 0,
        summarised: data.summarised === true,
      });
    } else if (type === "acceptance.notice" || type === "review.model") {
      entries.push({
        kind: "notice",
        key,
        agentName: str(data.agent_name) || null,
        model: modelLabel(str(data.provider_name), str(data.model)) || null,
        message: str(data.message),
      });
    } else if (type === "run.resumed") {
      const kept = Array.isArray(data.completed_nodes) ? data.completed_nodes.length : 0;
      entries.push({ kind: "resumed", key, kept, model: str(data.model) });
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
    } else if (type === "memory.recalled") {
      entries.push({
        kind: "memory",
        key,
        action: "recalled",
        agentName: str(data.agent_name) || null,
        query: str(data.query) || null,
        items: memoryRefs(data.items),
      });
    } else if (type === "memory.written") {
      const [item] = memoryRefs([data]);
      entries.push({
        kind: "memory",
        key,
        action: "written",
        agentName: str(data.agent_name) || null,
        item: { ...item, status: str(data.status) },
        reasons: Array.isArray(data.reasons) ? data.reasons.map(str).filter(Boolean) : [],
      });
    } else if (type === "tool.call" && MEMORY_TOOLS.has(str(data.tool))) {
      // Shown by the memory.* events; only a failure needs its own entry.
      memoryCalls.set(str(data.call_id), str(data.agent) || null);
    } else if (type === "tool.result" && memoryCalls.has(str(data.call_id))) {
      if (!data.ok) {
        const agentName = memoryCalls.get(str(data.call_id)) ?? null;
        entries.push({ kind: "memory", key, action: "failed", agentName, message: str(data.output) });
      }
    } else if (type === "tool.call") {
      const callId = str(data.call_id);
      toolIndex.set(callKey, entries.length);
      toolIndex.set(JSON.stringify(["", callId]), entries.length);
      entries.push({
        kind: "tool",
        key,
        callId,
        tool: str(data.tool),
        agent: str(data.agent) || null,
        agentName: str(data.agent_name) || null,
        args: (data.arguments as Record<string, unknown> | undefined) ?? {},
        requiresApproval: Boolean(data.requires_approval),
        approvalReason: str(data.approval_reason) || undefined,
        autoApproved: Boolean(data.auto_approved),
        preview: str(data.preview) || null,
        decisions: decisionsOf(data.decisions),
        warnings: Array.isArray(data.warnings) ? data.warnings.map(str).filter(Boolean) : [],
        approval: null,
        result: null,
      });
    } else if (type === "approval.requested") {
      const id = str(data.approval_id);
      const index = toolIndex.get(callKey);
      if (index !== undefined) approvalToCall.set(id, index);
      updateTool(index, { approval: { id, state: "pending", reason: null } });
    } else if (type === "approval.decided") {
      const id = str(data.approval_id);
      const state = data.approved ? "approved" : "rejected";
      updateTool(approvalToCall.get(id), {
        approval: { id, state, reason: str(data.reason) || null },
      });
    } else if (type === "approval.expired") {
      const id = str(data.approval_id);
      updateTool(approvalToCall.get(id), { approval: { id, state: "expired", reason: null } });
    } else if (type === "tool.result") {
      updateTool(toolIndex.get(callKey), {
        result: { ok: Boolean(data.ok), rejected: Boolean(data.rejected), output: str(data.output) },
      });
    } else if (type in END_EVENTS) {
      const text = str(data.result) || str(data.error);
      // The final summary is also the last agent message; show it once, in the result.
      const last = entries.at(-1);
      if (last?.kind === "message" && last.text === text) entries.pop();
      const status = type === "run.failed" && data.paused ? "paused" : END_EVENTS[type];
      entries.push({ kind: "end", key, status, text });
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
