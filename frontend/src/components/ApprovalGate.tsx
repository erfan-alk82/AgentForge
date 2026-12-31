import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { BookMarked, Check, ShieldAlert, X } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Decision } from "../lib/timeline";
import { MemoryWarnings } from "./MemoryWarnings";

type Props = {
  approvalId: string;
  approvalReason?: string;
  tool: string;
  /** Recorded decisions about the file being changed (workspace memory). */
  decisions?: readonly Decision[];
  /** Past trouble with the file being changed (project memory). */
  warnings?: readonly string[];
};

const PROMPTS: Record<string, string> = {
  write_file: "The agent wants to write this file.",
  edit_file: "The agent wants to change this file.",
  run_command: "The agent wants to run this command on your computer.",
};

/**
 * Blocks the timeline until the user approves or rejects.
 *
 * Safety: the gate never takes focus by itself. Stealing focus would let a
 * keystroke meant for something else approve an action nobody reviewed. It is
 * scrolled into view and announced instead; the A / R shortcuts only work once
 * the user has deliberately moved focus into the gate.
 */
export function ApprovalGate({ approvalId, tool, approvalReason, decisions = [], warnings = [] }: Props) {
  const id = useId();
  const gateRef = useRef<HTMLDivElement>(null);
  const [reason, setReason] = useState("");
  const [pending, setPending] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const prompt =
    PROMPTS[tool] ??
    (tool.startsWith("mcp_")
      ? "The agent wants to use a tool from an MCP server. Check the arguments."
      : "The agent wants to perform this action.");

  useEffect(() => {
    gateRef.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }, [approvalId]);

  const decide = async (decision: "approve" | "reject") => {
    setPending(decision);
    setError(null);
    try {
      await api.decideApproval(approvalId, decision, reason);
    } catch (err) {
      setError(errorMessage(err));
      setPending(null);
    }
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const isTyping = event.target instanceof HTMLInputElement;
    const hasModifier = event.ctrlKey || event.metaKey || event.altKey;
    if (isTyping || hasModifier || pending) return;
    if (event.key === "a") void decide("approve");
    if (event.key === "r") void decide("reject");
  };

  return (
    <div
      ref={gateRef}
      className="gate enter"
      tabIndex={-1}
      role="group"
      aria-labelledby={`${id}-title`}
      aria-describedby={`${id}-hint`}
      onKeyDown={handleKeyDown}
    >
      <p className="visually-hidden" role="status">
        Approval needed. {prompt}
      </p>
      <p className="gate__title" id={`${id}-title`}>
        <ShieldAlert size={16} aria-hidden /> Approval needed
      </p>
      <p className="gate__hint" id={`${id}-hint`}>
        {prompt} {approvalReason && <strong dir="auto">{approvalReason} </strong>}Review it above, then decide.
      </p>
      {decisions.length > 0 && (
        <div className="gate__decisions">
          <p className="gate__decisions-title">
            <BookMarked size={14} aria-hidden /> Recorded decisions about this file — check the
            change doesn’t go against them
          </p>
          <ul>
            {decisions.map((d) => (
              <li key={d.id}>
                <strong dir="auto">{d.title}</strong>
                {d.body && <span> — {d.body}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
      <MemoryWarnings warnings={warnings} />
      {error && (
        <p dir="auto" className="field__error" role="alert">
          {error}
        </p>
      )}
      <div className="gate__actions">
        <button
          type="button"
          className="btn btn--approve"
          onClick={() => void decide("approve")}
          disabled={pending !== null}
        >
          <Check size={16} aria-hidden /> {pending === "approve" ? "Approving…" : "Approve"}
          <kbd aria-hidden>A</kbd>
        </button>
        <button
          type="button"
          className="btn btn--danger"
          onClick={() => void decide("reject")}
          disabled={pending !== null}
        >
          <X size={16} aria-hidden /> {pending === "reject" ? "Rejecting…" : "Reject"}
          <kbd aria-hidden>R</kbd>
        </button>
        <label className="visually-hidden" htmlFor={`${id}-reason`}>
          Note for the agent (optional)
        </label>
        <input
          id={`${id}-reason`}
          className="input gate__reason"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          placeholder="Optional note for the agent, e.g. “use port 8080”"
          maxLength={2000}
        />
      </div>
    </div>
  );
}
