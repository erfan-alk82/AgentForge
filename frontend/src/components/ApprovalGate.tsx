import { useEffect, useId, useRef, useState } from "react";
import { Check, ShieldAlert, X } from "lucide-react";
import { api, errorMessage } from "../api/client";

type Props = {
  approvalId: string;
  tool: string;
};

const PROMPTS: Record<string, string> = {
  write_file: "The agent wants to write this file.",
  run_command: "The agent wants to run this command on your computer.",
};

/** Blocks the timeline until the user approves or rejects. A / R are shortcuts when focused. */
export function ApprovalGate({ approvalId, tool }: Props) {
  const id = useId();
  const approveRef = useRef<HTMLButtonElement>(null);
  const [reason, setReason] = useState("");
  const [pending, setPending] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    approveRef.current?.focus({ preventScroll: false });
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

  const handleKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.target instanceof HTMLInputElement || pending) return;
    if (event.key === "a") void decide("approve");
    if (event.key === "r") void decide("reject");
  };

  return (
    <div
      className="gate enter"
      role="group"
      aria-labelledby={`${id}-title`}
      aria-describedby={`${id}-hint`}
      onKeyDown={handleKeyDown}
    >
      <p className="gate__title" id={`${id}-title`}>
        <ShieldAlert size={16} aria-hidden /> Approval needed
      </p>
      <p className="gate__hint" id={`${id}-hint`}>
        {PROMPTS[tool] ?? "The agent wants to perform this action."} Review it above, then decide.
      </p>
      {error && (
        <p className="field__error" role="alert">
          {error}
        </p>
      )}
      <div className="gate__actions">
        <button
          ref={approveRef}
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
