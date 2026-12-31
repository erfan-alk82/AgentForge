import { useCallback, useId, useState } from "react";
import { ExternalLink, MessageSquare, RefreshCw } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { PullReview, ReviewThread } from "../api/types";
import { navigate, routeHref } from "../hooks/useHashRoute";
import { useResource } from "../hooks/useResource";
import { Drawer } from "./Drawer";
import { LoadError, LoadingState } from "./States";

/** What reviewers said about the task's pull request, and a follow-up for the chosen threads. */
export function ReviewComments({ runId }: { runId: string }) {
  const [isOpen, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="btn" onClick={() => setOpen(true)}>
        <MessageSquare size={16} aria-hidden /> Review comments
      </button>
      {isOpen && <ReviewDrawer runId={runId} onClose={() => setOpen(false)} />}
    </>
  );
}

function ReviewDrawer({ runId, onClose }: { runId: string; onClose: () => void }) {
  const id = useId();
  const review = useResource(useCallback(() => api.pullReview(runId), [runId]));
  // Until the person picks, the threads of people who can write to the repository.
  const [picked, setPicked] = useState<number[] | null>(null);
  const [instructions, setInstructions] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const threads = review.data?.threads ?? [];
  const chosen = picked ?? threads.filter((t) => t.trusted && !t.resolved).map((t) => t.id);

  const address = async () => {
    if (busy) return;
    if (chosen.length === 0) {
      setError("Choose at least one comment.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const run = await api.addressComments(runId, chosen, instructions);
      navigate(routeHref.run(run.id));
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  };
  const toggle = (thread: number) => {
    setError(null);
    setPicked(chosen.includes(thread) ? chosen.filter((x) => x !== thread) : [...chosen, thread]);
  };

  return (
    <Drawer
      isOpen
      size="lg"
      title="Review comments"
      description="Choose what an agent should work on. It continues on the same branch, and you check the push and the replies."
      onClose={onClose}
      onSubmit={threads.length > 0 ? () => void address() : undefined}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Close
          </button>
          {threads.length > 0 && (
            <button type="submit" className="btn btn--primary" disabled={busy} aria-busy={busy}>
              {busy
                ? "Starting…"
                : `Address ${chosen.length} ${chosen.length === 1 ? "comment" : "comments"}`}
            </button>
          )}
        </>
      }
    >
      {!review.data && !review.error && <LoadingState label="Loading comments" />}
      {!review.data && review.error && <LoadError message={review.error} onRetry={review.reload} />}
      {review.data && <Verdicts review={review.data} onRefresh={review.reload} />}
      {threads.length > 0 && (
        <>
          <fieldset className="form-section">
            <legend className="field__label">Comments on the code</legend>
            <div className="threads">
              {threads.map((thread) => (
                <Thread
                  key={thread.id}
                  thread={thread}
                  isChosen={chosen.includes(thread.id)}
                  onToggle={() => toggle(thread.id)}
                />
              ))}
            </div>
          </fieldset>
          <div className="field">
            <label className="field__label" htmlFor={`${id}-more`}>
              Extra instruction (optional)
            </label>
            <textarea
              id={`${id}-more`}
              className="textarea textarea--short"
              rows={3}
              value={instructions}
              onChange={(e) => setInstructions(e.target.value)}
            />
          </div>
        </>
      )}
      {error && (
        <div dir="auto" className="notice notice--error" role="alert">
          {error}
        </div>
      )}
    </Drawer>
  );
}

const VERDICT: Record<string, { tone: string; label: string }> = {
  APPROVED: { tone: "completed", label: "Approved" },
  CHANGES_REQUESTED: { tone: "awaiting_approval", label: "Changes requested" },
  DISMISSED: { tone: "cancelled", label: "Dismissed" },
};
const COMMENTED = { tone: "cancelled", label: "Commented" };

function Verdicts({ review, onRefresh }: { review: PullReview; onRefresh: () => Promise<void> }) {
  const [isChecking, setChecking] = useState(false);
  const refresh = async () => {
    setChecking(true);
    await onRefresh();
    setChecking(false);
  };
  const isEmpty = review.reviews.length === 0 && review.threads.length === 0;
  return (
    <>
      <div className="form-actions">
        <a className="btn" href={review.url} target="_blank" rel="noopener noreferrer">
          View pull request <ExternalLink size={13} aria-hidden />
        </a>
        <button
          type="button"
          className="btn"
          disabled={isChecking}
          aria-busy={isChecking}
          onClick={() => void refresh()}
        >
          <RefreshCw size={16} aria-hidden /> Check again
        </button>
      </div>
      {isEmpty && (
        <div className="empty">
          <h3 className="empty__title">No review yet</h3>
          <p>Comments appear here when someone reviews the pull request on GitHub.</p>
        </div>
      )}
      {review.reviews.length > 0 && (
        <ul className="talk" aria-label="Reviews">
          {review.reviews.map((verdict, index) => {
            const { tone, label } = VERDICT[verdict.state] ?? COMMENTED;
            return (
              <li key={index} className="talk__item">
                <p className="talk__head">
                  <strong>{verdict.author}</strong>
                  <span dir="auto" className="badge" data-status={tone}>
                    {label}
                  </span>
                </p>
                {verdict.body && <p dir="auto" className="github-text">{verdict.body}</p>}
              </li>
            );
          })}
        </ul>
      )}
      {!isEmpty && review.threads.length === 0 && (
        <p className="field__hint">
          Nobody commented on a line of code, so there is nothing to hand to an agent.
        </p>
      )}
    </>
  );
}

type ThreadProps = { thread: ReviewThread; isChosen: boolean; onToggle: () => void };

function Thread({ thread, isChosen, onToggle }: ThreadProps) {
  const id = useId();
  return (
    <div className="thread" data-chosen={isChosen}>
      <label className="thread__pick">
        <input
          type="checkbox"
          checked={isChosen}
          aria-describedby={thread.trusted ? undefined : `${id}-who`}
          onChange={onToggle}
        />
        <span className="mono">
          {thread.path}
          {thread.line !== null && `:${thread.line}`}
          {thread.resolved && " "}
          {thread.resolved && <span className="tag">resolved</span>}
        </span>
      </label>
      {!thread.trusted && (
        <p className="field__hint" id={`${id}-who`}>
          From someone who can’t write to the repository. Read it before you choose it.
        </p>
      )}
      {thread.comments.map((said, index) => (
        <div key={index} className="thread__said">
          <strong>{said.author}</strong>
          <p dir="auto" className="github-text">{said.body}</p>
        </div>
      ))}
    </div>
  );
}
