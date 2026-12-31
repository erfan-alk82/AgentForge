import { useEffect, useState } from "react";
import { api, errorMessage } from "../api/client";
import type { PullStatus as Status } from "../api/types";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";

const CHECKS: Record<Status["checks"], string> = {
  pending: "checks running",
  passed: "checks passed",
  failed: "checks failed",
  not_run: "checks did not run",
  none: "no checks",
};
const REVIEWS: Record<Status["review"], string> = {
  approved: "approved",
  changes_requested: "changes requested",
  none: "not reviewed",
};

export function describeStatus(status: Status): string {
  const pull =
    status.state === "open"
      ? `Pull request open · ${CHECKS[status.checks]} · ${REVIEWS[status.review]}`
      : `Pull request ${status.state}`;
  return status.issue_state ? `${pull} · issue ${status.issue_state}` : pull;
}

/** How a task's pull request stands, and the cleanup once it is merged. */
export function PullStatus({ runId }: { runId: string }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [turn, setTurn] = useState(0);

  useEffect(() => {
    let isCurrent = true;
    // A task without a pull request has no status to show.
    api
      .pullStatus(runId)
      .then((found) => isCurrent && setStatus(found))
      .catch(() => undefined);
    return () => {
      isCurrent = false;
    };
  }, [runId, turn]);

  if (!status?.state) return null;

  const cleanUp = async () => {
    const confirmed = await confirmAction({
      message:
        "Delete the merged branch and its working copy on this computer? GitHub is not changed.",
      confirmLabel: "Clean up",
    });
    if (!confirmed) return;
    setMessage(null);
    try {
      await api.cleanUpRun(runId);
      toast("Cleaned up");
    } catch (err) {
      setMessage(errorMessage(err));
    }
  };

  return (
    <span className="form-actions">
      <span className="field__hint">{describeStatus(status)}</span>
      {status.state === "merged" ? (
        <button type="button" className="btn btn--ghost" onClick={() => void cleanUp()}>
          Clean up branch
        </button>
      ) : (
        <button type="button" className="btn btn--ghost" onClick={() => setTurn(turn + 1)}>
          Refresh
        </button>
      )}
      {message && (
        <span dir="auto" className="field__error" role="alert">
          {message}
        </span>
      )}
    </span>
  );
}
