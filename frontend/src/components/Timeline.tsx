import { Answer } from "./Answer";
import {
  Archive,
  ArrowUpCircle,
  Ban,
  BookMarked,
  BookPlus,
  CheckCircle2,
  Cpu,
  FilePen,
  FileText,
  FolderOpen,
  Pause,
  MessageSquare,
  PenLine,
  Play,
  RotateCcw,
  Search,
  ShieldAlert,
  Shuffle,
  ShieldCheck,
  SquareTerminal,
  Wrench,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import type { EndStatus, MemoryEntry, TimelineEntry, ToolEntry } from "../lib/timeline";
import { routeHref } from "../hooks/useHashRoute";
import { ApprovalGate } from "./ApprovalGate";
import { CopyButton } from "./ui/CopyButton";
import { DiffView } from "./DiffView";
import { ROLE_LABEL, type AgentRole } from "../lib/plan";

function AgentBadge({ agent, name }: { agent: string; name?: string | null }) {
  const role = ROLE_LABEL[agent as AgentRole] ?? agent;
  return (
    <span dir="auto" className="agent-badge" data-agent={agent} title={name ? role : undefined}>
      {name || role}
    </span>
  );
}

const TOOL_META: Record<string, { icon: LucideIcon; verb: string }> = {
  list_directory: { icon: FolderOpen, verb: "Listed" },
  read_file: { icon: FileText, verb: "Read" },
  write_file: { icon: PenLine, verb: "Write" },
  edit_file: { icon: FilePen, verb: "Edit" },
  search_files: { icon: Search, verb: "Searched" },
  run_command: { icon: SquareTerminal, verb: "Run command" },
};

const PREVIEW_CHARS = 4000;

const DECISION_LABEL = {
  approved: "Approved",
  rejected: "Rejected",
  expired: "Not decided — run ended",
} as const;

export function Timeline({ entries }: { entries: readonly TimelineEntry[] }) {
  return (
    <ol className="timeline" aria-label="Run activity">
      {entries.map((entry) => (
        <TimelineRow key={entry.key} entry={entry} />
      ))}
    </ol>
  );
}

function TimelineRow({ entry }: { entry: TimelineEntry }) {
  switch (entry.kind) {
    case "start":
      return (
        <Row icon={Play} label={<><strong>Started</strong> in <span className="mono">{entry.workspace}</span></>} />
      );
    case "resumed":
      return (
        <Row
          icon={Play}
          label={
            <>
              <strong>Continued</strong> after it stopped
              {entry.model && ` · now on ${entry.model}`}
              {entry.kept > 0 && ` · kept ${entry.kept} finished ${entry.kept === 1 ? "agent" : "agents"}`}
            </>
          }
        />
      );
    case "message":
      return (
        <Row
          icon={MessageSquare}
          label={entry.agent ? <AgentBadge agent={entry.agent} /> : <strong>Agent</strong>}
        >
          <div className="tl-message"><Answer text={entry.text} /></div>
        </Row>
      );
    case "phase":
      return (
        <li className="tl-phase">
          <AgentBadge agent={entry.agent} /> <span dir="auto">{entry.title}</span>
        </li>
      );
    case "model":
      return (
        <Row
          icon={Cpu}
          label={
            <>
              <strong dir="auto">{entry.agentName}</strong> uses <span className="mono">{entry.model}</span>
            </>
          }
        >
          <p dir="auto" className="tl-message">{entry.reason}</p>
        </Row>
      );
    case "fallback":
      return (
        <Row
          icon={Shuffle}
          tone="gate"
          label={
            <>
              <strong dir="auto">{entry.agentName}</strong> switched from {entry.from} to <span className="mono">{entry.model}</span>
            </>
          }
        >
          <p className="tl-message">
            {entry.from}: {entry.reason}.
          </p>
          {entry.message && <p dir="auto" className="field__hint">{entry.message}</p>}
        </Row>
      );
    case "escalation":
      return (
        <Row
          icon={entry.from ? ArrowUpCircle : RotateCcw}
          tone="gate"
          label={
            entry.from ? (
              <>
                <strong dir="auto">{entry.agentName}</strong> moved up from the {entry.from} tier to the {entry.tier} tier,{" "}
                <span className="mono">{entry.model}</span>
              </>
            ) : (
              <>
                <strong dir="auto">{entry.agentName}</strong> tries again on the {entry.tier} tier
              </>
            )
          }
        >
          <p dir="auto" className="tl-message">{entry.reason}</p>
        </Row>
      );
    case "compacted":
      return (
        <Row
          icon={Archive}
          label={
            <>
              <strong dir="auto">{entry.agentName}</strong>’s older history was{" "}
              {entry.summarised ? "summarized" : "dropped"}
            </>
          }
        >
          <p className="tl-message">
            {entry.messages} earlier {entry.messages === 1 ? "message" : "messages"} left out to fit
            the context window. The task, the specification and the latest step are kept.
          </p>
        </Row>
      );
    case "notice":
      return (
        <Row
          icon={ShieldCheck}
          label={
            entry.model ? (
              <>
                <strong dir="auto">{entry.agentName}</strong> reviews with <span className="mono">{entry.model}</span>
              </>
            ) : (
              <strong>Acceptance tests</strong>
            )
          }
        >
          <p dir="auto" className="tl-message">{entry.message}</p>
        </Row>
      );
    case "review":
      return (
        <Row
          icon={entry.verdict === "approve" ? ShieldCheck : ShieldAlert}
          tone={entry.verdict === "approve" ? "ok" : "gate"}
          label={
            <strong>{entry.verdict === "approve" ? "Review: approved" : "Review: changes requested"}</strong>
          }
        >
          {entry.summary && <p dir="auto" className="tl-message">{entry.summary}</p>}
          {entry.issues.length > 0 && (
            <ul className="tl-issues">
              {entry.issues.map((issue) => (
                <li key={issue}>{issue}</li>
              ))}
            </ul>
          )}
        </Row>
      );
    case "tool":
      return <ToolRow entry={entry} />;
    case "memory":
      return <MemoryRow entry={entry} />;
    case "end":
      return <EndRow status={entry.status} text={entry.text} />;
  }
}

function MemoryRow({ entry }: { entry: MemoryEntry }) {
  const who = entry.agentName ? <strong dir="auto">{entry.agentName}</strong> : null;
  if (entry.action === "failed") {
    return (
      <Row icon={BookPlus} tone="error" label={<>{who} could not use memory</>}>
        <p dir="auto" className="tl-message">{entry.message}</p>
      </Row>
    );
  }
  if (entry.action === "written") {
    const waits = entry.item.status === "proposed";
    return (
      <Row
        icon={BookPlus}
        tone={waits ? "gate" : undefined}
        label={
          <>
            {who} {waits ? "proposed a memory" : "remembered"} <span className="memory-kind">{entry.item.kind}</span>{" "}
            “{entry.item.title}”
          </>
        }
      >
        {waits && (
          <p className="field__hint">
            Waits for you on the <a href={routeHref.memory}>Memory page</a>: {entry.reasons.join("; ")}.
          </p>
        )}
      </Row>
    );
  }
  const count = entry.items.length;
  const label = entry.agentName ? (
    <>
      {who} recalled {count} {count === 1 ? "memory" : "memories"}
      {entry.query && <> for “{entry.query}”</>}
    </>
  ) : (
    <>
      <strong>Brief</strong> includes {count} {count === 1 ? "memory" : "memories"} from this workspace
    </>
  );
  return (
    <Row icon={BookMarked} label={label}>
      {count > 0 && (
        <details className="output">
          <summary>What and why</summary>
          <ul className="tl-memories">
            {entry.items.map((item) => (
              <li key={item.id}>
                <span className="memory-kind">{item.kind}</span> {item.title}
                <span className="field__hint"> — {item.reason}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </Row>
  );
}

function ToolRow({ entry }: { entry: ToolEntry }) {
  const meta = TOOL_META[entry.tool] ?? { icon: Wrench, verb: "Call" };
  const isPending = entry.approval?.state === "pending";
  const failed = entry.result && !entry.result.ok;
  const isRefused = entry.approval?.state === "rejected" || entry.approval?.state === "expired";
  const tone = isPending ? "gate" : failed || isRefused ? "error" : entry.result ? "ok" : undefined;
  const target = describeTarget(entry);

  return (
    <Row
      icon={meta.icon}
      tone={tone}
      label={
        <>
          {entry.agent && <AgentBadge agent={entry.agent} name={entry.agentName} />}
          <strong>{meta.verb}</strong>
          {target && <span className="mono">{target}</span>}
          {entry.autoApproved && (
            <span className="decision" data-approved="true" title="Allowed by this task's approval settings">
              <CheckCircle2 size={12} aria-hidden /> Auto-approved
            </span>
          )}
          {entry.approval && entry.approval.state !== "pending" && (
            <span className="decision" data-approved={entry.approval.state === "approved"}>
              {entry.approval.state === "approved" ? <CheckCircle2 size={12} aria-hidden /> : <Ban size={12} aria-hidden />}
              {DECISION_LABEL[entry.approval.state]}
              {entry.approval.reason ? ` — “${entry.approval.reason}”` : ""}
            </span>
          )}
        </>
      }
    >
      <ToolDetail entry={entry} />
      {isPending && entry.approval && (
        <ApprovalGate approvalId={entry.approval.id} tool={entry.tool}
          approvalReason={entry.approvalReason}
          decisions={entry.decisions}
          warnings={entry.warnings}
        />
      )}
      {!isPending && entry.approval && entry.approvalReason && (
        <p dir="auto" className="field__hint">{entry.approvalReason}</p>
      )}
      {!isPending && entry.decisions.length > 0 && (
        <p className="field__hint">
          Recorded decisions about this file: {entry.decisions.map((d) => `“${d.title}”`).join(", ")}
        </p>
      )}
      {entry.result && !entry.result.rejected && <ToolOutput entry={entry} />}
    </Row>
  );
}

function ToolDetail({ entry }: { entry: ToolEntry }) {
  if (entry.tool === "run_command") {
    return (
      <div className="copyable">
        <pre className="code-block">{`$ ${String(entry.args.command ?? "")}`}</pre>
        <CopyButton text={String(entry.args.command ?? "")} what="command" />
      </div>
    );
  }
  if (entry.preview) {
    const isPending = entry.approval?.state === "pending";
    return (
      <details className="output" open={isPending}>
        <summary>Changes</summary>
        <DiffView diff={entry.preview} />
      </details>
    );
  }
  if (entry.tool === "write_file" && entry.approval) {
    const content = String(entry.args.content ?? "");
    return (
      <details className="output" open={entry.approval.state === "pending"}>
        <summary>File content ({content.length} characters)</summary>
        <pre className="code-block">{truncate(content)}</pre>
      </details>
    );
  }
  return null;
}

function ToolOutput({ entry }: { entry: ToolEntry }) {
  const result = entry.result!;
  if (!result.ok)
    return (
      <div className="copyable">
        <pre className="code-block code-block--error">{truncate(result.output)}</pre>
        <CopyButton text={result.output} what="error" />
      </div>
    );
  const isShort = result.output.length < 160 && !result.output.includes("\n");
  if (isShort) return <p dir="ltr" className="tl-message">{result.output}</p>;
  return (
    <details className="output" open={entry.tool === "run_command"}>
      <summary>Output</summary>
      <div className="copyable">
        <pre className="code-block">{truncate(result.output)}</pre>
        <CopyButton text={result.output} what="output" />
      </div>
    </details>
  );
}

function EndRow({ status, text }: { status: EndStatus; text: string }) {
  const config = {
    completed: { icon: CheckCircle2, title: "Done", tone: "ok" as const },
    paused: { icon: Pause, title: "Paused", tone: "gate" as const },
    failed: { icon: XCircle, title: "Failed", tone: "error" as const },
    cancelled: { icon: Ban, title: "Cancelled", tone: undefined },
  }[status];
  return (
    <Row icon={config.icon} tone={config.tone} label={<strong dir="auto">{config.title}</strong>}>
      <div className={`result result--${status} enter`} role={status === "failed" ? "alert" : "status"}>
        {status === "completed" ? (
          <div className="result__text"><Answer text={text} /></div>
        ) : (
          <p dir="auto" className="result__text">{text || (status === "cancelled" ? "The run was stopped." : "")}</p>
        )}
      </div>
    </Row>
  );
}

type RowProps = {
  icon: LucideIcon;
  label: React.ReactNode;
  tone?: "ok" | "error" | "gate";
  children?: React.ReactNode;
};

function Row({ icon: Icon, label, tone, children }: RowProps) {
  return (
    <li className="tl-item" data-tone={tone}>
      <span className="tl-item__icon" aria-hidden>
        <Icon size={13} />
      </span>
      <div className="tl-item__body">
        <div dir="auto" className="tl-item__label">{label}</div>
        {children}
      </div>
    </li>
  );
}

function describeTarget(entry: ToolEntry): string {
  if (entry.tool === "run_command") return "";
  if (entry.tool === "search_files") return `“${String(entry.args.pattern ?? "")}”`;
  const path = entry.args.path;
  return typeof path === "string" && path ? path : entry.tool === "list_directory" ? "." : entry.tool;
}

function truncate(text: string): string {
  return text.length > PREVIEW_CHARS ? `${text.slice(0, PREVIEW_CHARS)}\n…` : text;
}
