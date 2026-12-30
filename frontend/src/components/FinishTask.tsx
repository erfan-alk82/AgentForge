import { useCallback, useState } from "react";
import { ExternalLink, GitBranch, GitPullRequest } from "lucide-react";
import { api } from "../api/client";
import type { FinishState } from "../api/types";
import { useResource } from "../hooks/useResource";
import { FinishDrawer } from "./github/FinishDrawer";
import { PullStatus } from "./PullStatus";
import { ReviewComments } from "./ReviewComments";
import { UpdateBranch } from "./UpdateBranch";
import { LoadError } from "./States";

/** Where the work of a finished issue task stands, and the next step for it. */
export function FinishTask({
  runId,
  parentId = null,
}: {
  runId: string;
  parentId?: string | null;
}) {
  const state = useResource(useCallback(() => api.finishState(runId), [runId]));
  const [sent, setSent] = useState<FinishState | null>(null);
  const [isOpen, setOpen] = useState(false);
  const done = sent ?? state.data ?? null;

  if (state.error && state.data === undefined) {
    return (
      <LoadError
        message={`Couldn’t tell whether this work was committed. ${state.error}`}
        onRetry={state.reload}
      />
    );
  }
  // Until it is known, a button could offer a step that was already taken.
  if (state.data === undefined) return null;
  return (
    <div className="finish">
      <p className="finish__state" role="status">
        {done ? (
          <>
            <GitBranch size={16} aria-hidden />
            <span>
              {doneInWords(done)} <span className="mono">{done.branch}</span>
            </span>
          </>
        ) : (
          "The changes are only in the task’s folder so far."
        )}
      </p>
      {done?.url && <PullStatus runId={runId} />}
      {done?.url && <UpdateBranch runId={runId} />}
      <div className="form-actions">
        {done?.url && (
          <a className="btn btn--primary" href={done.url} target="_blank" rel="noopener noreferrer">
            <GitPullRequest size={16} aria-hidden /> View pull request
            <ExternalLink size={13} aria-hidden />
          </a>
        )}
        {done?.url && <ReviewComments runId={runId} />}
        <button
          type="button"
          className={done?.url ? "btn" : "btn btn--primary"}
          onClick={() => setOpen(true)}
        >
          {!done?.url && <GitPullRequest size={16} aria-hidden />}
          {done?.url ? "Commit again" : done ? "Open pull request" : "Commit and open pull request"}
        </button>
      </div>
      {isOpen && (
        <FinishDrawer
          runId={runId}
          parentId={parentId}
          onClose={() => setOpen(false)}
          onDone={(next) => {
            setSent(next);
            setOpen(false);
          }}
        />
      )}
    </div>
  );
}

function doneInWords(done: FinishState): string {
  if (done.url) return "The pull request is open from";
  return done.pushed ? "Pushed, without a pull request, to" : "Committed, but not pushed, on";
}
