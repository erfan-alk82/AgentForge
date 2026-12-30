import { useCallback, useState } from "react";
import { MessageSquare } from "lucide-react";
import { api, errorMessage } from "../api/client";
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
  const load = useCallback(() => api.pullReview(runId), [runId]);
  const review = useResource(load);
  // Until the person picks, the threads of people who can write to the repository.
  const [picked, setPicked] = useState<number[] | null>(null);
  const [instructions, setInstructions] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const threads = review.data?.threads ?? [];
  const chosen =
    picked ?? threads.filter((t) => t.trusted && !t.resolved).map((t) => t.id);

  const address = async () => {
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

  return (
    <Drawer
      isOpen
      size="lg"
      title="Review comments"
      description="The follow-up works on the same branch. Replies are previewed before sending."
      onClose={onClose}
      onSubmit={() => void address()}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Close
          </button>
          <button
            type="submit"
            className="btn btn--primary"
            disabled={busy || chosen.length === 0}
            aria-busy={busy}
          >
            Address comments
          </button>
        </>
      }
    >
      {review.loading && !review.data && <LoadingState label="Loading comments" />}
      {review.error && !review.data && (
        <LoadError message={review.error} onRetry={() => void review.reload()} />
      )}
      {review.data?.reviews.map((verdict, index) => (
        <p key={index} className="issue__text">
          {verdict.author} ({verdict.state.toLowerCase().replace("_", " ")}) {verdict.body}
        </p>
      ))}
      {review.data && threads.length === 0 && <p className="field__hint">No comments on lines.</p>}
      {threads.map((thread) => (
        <label className="check" key={thread.id}>
          <input
            type="checkbox"
            checked={chosen.includes(thread.id)}
            onChange={(e) =>
              setPicked(
                e.target.checked ? [...chosen, thread.id] : chosen.filter((i) => i !== thread.id),
              )
            }
          />
          <span className="check__label">
            <span className="mono">
              {thread.path}:{thread.line ?? "?"}
            </span>
            {!thread.trusted && " (no write access)"}
            {thread.resolved && " (resolved)"}
            {thread.comments.map((said, index) => (
              <span key={index} className="issue__text">
                {" "}
                {said.author}: {said.body}
              </span>
            ))}
          </span>
        </label>
      ))}
      <label className="field">
        <span className="field__label">Additional instructions</span>
        <textarea
          className="textarea"
          value={instructions}
          onChange={(e) => setInstructions(e.target.value)}
        />
      </label>
      {error && (
        <div className="notice notice--error" role="alert">
          {error}
        </div>
      )}
    </Drawer>
  );
}
