import { useCallback, useEffect, useId, useRef, useState } from "react";
import { api, errorMessage } from "../../api/client";
import type { FinishOptions, FinishPlan, FinishState, ReviewThread } from "../../api/types";
import { useResource } from "../../hooks/useResource";
import { toast } from "../../lib/toast";
import { Drawer } from "../Drawer";
import { LoadError } from "../States";
import { FinishPreview } from "./FinishPreview";

const DEFAULTS: FinishOptions = {
  close: true,
  message: "",
  push: true,
  open_pull: true,
  comment: "",
};
const NO_THREADS: ReviewThread[] = [];

type Props = {
  runId: string;
  parentId: string | null;
  onClose: () => void;
  onDone: (state: FinishState) => void;
};

/** What the button does now: the words say exactly what leaves this computer. */
function actionLabel(plan: FinishPlan): string {
  const steps = [
    plan.files.length > 0 && "commit",
    plan.push && "push",
    plan.open_pull && "open pull request",
  ].filter(Boolean) as string[];
  const text =
    steps.length > 1
      ? `${steps.slice(0, -1).join(", ")} and ${steps.at(-1)}`
      : (steps[0] ?? "finish");
  return text[0].toUpperCase() + text.slice(1);
}

/** Commit, push and open the pull request of a finished issue task, after one preview. */
export function FinishDrawer({ runId, parentId, onClose, onDone }: Props) {
  const id = useId();
  const [options, setOptions] = useState(DEFAULTS);
  const [plan, setPlan] = useState<FinishPlan | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const previewRef = useRef<HTMLDivElement>(null);
  // A follow-up answers the threads of the pull request its task opened.
  const review = useResource(
    useCallback(async () => (parentId ? answerable(parentId) : NO_THREADS), [parentId]),
  );

  // The follow-up's own answers fill the fields still empty; the person edits and sends.
  useEffect(() => {
    let isCurrent = true;
    if (!parentId) return;
    api
      .replyDrafts(runId)
      .then((drafts) => {
        if (isCurrent && Object.keys(drafts ?? {}).length > 0) {
          setOptions((old) => ({ ...old, replies: { ...drafts, ...old.replies } }));
        }
      })
      .catch(() => undefined);
    return () => {
      isCurrent = false;
    };
  }, [parentId, runId]);

  // The preview is below the form: bring it into view, for eyes and for screen readers.
  useEffect(() => {
    if (!plan) return;
    previewRef.current?.focus({ preventScroll: true });
    previewRef.current?.scrollIntoView?.({ block: "start" });
  }, [plan]);

  // What is on screen is what gets sent: any change asks for a new preview.
  const change = (next: Partial<FinishOptions>) => {
    setOptions((old) => ({ ...old, ...next }));
    setPlan(null);
  };
  // Closing while it is being sent would hide whether it worked.
  const isSending = busy && plan !== null;
  const close = () => {
    if (!isSending) onClose();
  };
  const act = async () => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      if (!plan) {
        setPlan(await api.previewFinish(runId, options));
      } else {
        const state = await api.finishRun(runId, options, plan.digest);
        toast(state.url ? "Pull request is open" : state.pushed ? "Branch pushed" : "Committed");
        onDone(state);
      }
    } catch (err) {
      setPlan(null);
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const check = (key: "close" | "push" | "open_pull" | "per_step", label: string, hint: string) => (
    <label className="check">
      <input
        type="checkbox"
        checked={options[key] ?? false}
        aria-describedby={`${id}-${key}-hint`}
        onChange={(e) => change({ [key]: e.target.checked })}
      />
      <span dir="auto" className="check__label">{label}</span>
      <span dir="auto" className="check__hint" id={`${id}-${key}-hint`}>
        {hint}
      </span>
    </label>
  );

  return (
    <Drawer
      isOpen
      size="lg"
      title="Commit and open pull request"
      description="Nothing leaves this computer until you have seen the preview and confirmed it."
      onClose={close}
      onSubmit={() => void act()}
      footer={
        <>
          <button type="button" className="btn" disabled={isSending} onClick={close}>
            Cancel
          </button>
          <button type="submit" className="btn btn--primary" disabled={busy} aria-busy={busy}>
            {!plan
              ? busy
                ? "Reading the changes…"
                : "Show preview"
              : busy
                ? "Sending…"
                : actionLabel(plan)}
          </button>
        </>
      }
    >
      <fieldset className="form-section">
        <legend className="field__label">What to do</legend>
        {check("per_step", "One commit for each step", "Off: one commit with all the changes.")}
        {check("push", "Push the branch", "Off: the work is only committed in the task’s folder.")}
        {options.push &&
          check("open_pull", "Open a pull request", "An open one for this branch is used again.")}
        {check(
          "close",
          "Close the issue when this is merged",
          "Off: the pull request only refers to the issue.",
        )}
      </fieldset>
      <div className="field">
        <label className="field__label" htmlFor={`${id}-message`}>
          Commit message (optional)
        </label>
        <input
          id={`${id}-message`}
          className="input"
          value={options.message}
          aria-describedby={`${id}-message-hint`}
          onChange={(e) => change({ message: e.target.value })}
        />
        <span className="field__hint" id={`${id}-message-hint`}>
          Empty: the issue’s title, in the repository’s commit style.
        </span>
      </div>
      {options.push && (
        <div className="field">
          <label className="field__label" htmlFor={`${id}-comment`}>
            Comment on the issue (optional)
          </label>
          <textarea
            id={`${id}-comment`}
            className="textarea textarea--short"
            rows={3}
            value={options.comment}
            onChange={(e) => change({ comment: e.target.value })}
          />
        </div>
      )}
      {options.push && review.error && !review.data && (
        <LoadError
          message={`Couldn’t load the review comments you could answer. ${review.error}`}
          onRetry={review.reload}
        />
      )}
      {options.push && options.open_pull && (review.data ?? []).length > 0 && (
        <Replies
          threads={review.data ?? []}
          replies={options.replies ?? {}}
          onChange={(replies) => change({ replies })}
        />
      )}
      {error && (
        <div dir="auto" className="notice notice--error" role="alert">
          {error}
        </div>
      )}
      {plan && (
        <div
          ref={previewRef}
          tabIndex={-1}
          className="finish-preview"
          role="group"
          aria-label="Preview"
        >
          <FinishPreview plan={plan} />
        </div>
      )}
    </Drawer>
  );
}

/** The parent task may have no pull request, which is not an error here. */
async function answerable(parentId: string): Promise<ReviewThread[]> {
  const state = await api.finishState(parentId);
  return state?.url ? (await api.pullReview(parentId)).threads : NO_THREADS;
}

type RepliesProps = {
  threads: ReviewThread[];
  replies: Record<string, string>;
  onChange: (replies: Record<string, string>) => void;
};

function Replies({ threads, replies, onChange }: RepliesProps) {
  const id = useId();
  return (
    <fieldset className="form-section">
      <legend className="field__label">Answer review comments (optional)</legend>
      {threads.map((thread) => (
        <div className="field finish-reply" key={thread.id}>
          <label className="field__label" htmlFor={`${id}-${thread.id}`}>
            Reply to {thread.comments[0]?.author} on {thread.path}
          </label>
          <p dir="auto" className="field__hint github-text" id={`${id}-${thread.id}-said`}>
            {thread.comments[0]?.body}
          </p>
          <textarea
            id={`${id}-${thread.id}`}
            className="textarea textarea--short"
            rows={2}
            aria-describedby={`${id}-${thread.id}-said`}
            value={replies[thread.id] ?? ""}
            onChange={(e) => onChange({ ...replies, [thread.id]: e.target.value })}
          />
        </div>
      ))}
    </fieldset>
  );
}
