import { useEffect, useId, useState } from "react";
import { GitPullRequest } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { FinishOptions, FinishPlan, FinishState, ReviewThread } from "../api/types";
import { toast } from "../lib/toast";
import { Drawer } from "./Drawer";
import { PullStatus } from "./PullStatus";
import { ReviewComments } from "./ReviewComments";
import { UpdateBranch } from "./UpdateBranch";

const DEFAULTS: FinishOptions = {
  close: true,
  message: "",
  push: true,
  open_pull: true,
  comment: "",
};

/** Commit, push and open the pull request of a finished issue task, after one preview. */
export function FinishTask({ runId, parentId = null }: { runId: string; parentId?: string | null }) {
  const [done, setDone] = useState<FinishState | null>(null);
  const [isOpen, setOpen] = useState(false);

  useEffect(() => {
    let isCurrent = true;
    api
      .finishState(runId)
      .then((state) => isCurrent && setDone(state))
      .catch(() => undefined);
    return () => {
      isCurrent = false;
    };
  }, [runId]);

  return (
    <div className="form-actions">
      <button type="button" className="btn btn--primary" onClick={() => setOpen(true)}>
        <GitPullRequest size={16} aria-hidden /> Commit and open pull request
      </button>
      {done && (
        <span className="field__hint">
          {done.pushed ? "Pushed" : "Committed on"} {done.branch}.{" "}
          {done.url && (
            <a href={done.url} target="_blank" rel="noopener noreferrer">
              Pull request
            </a>
          )}
        </span>
      )}
      {done?.url && <PullStatus runId={runId} />}
      {done?.url && <UpdateBranch runId={runId} />}
      {done?.url && <ReviewComments runId={runId} />}
      {isOpen && (
        <FinishDrawer
          runId={runId}
          parentId={parentId}
          onClose={() => setOpen(false)}
          onDone={(state) => {
            setDone(state);
            setOpen(false);
          }}
        />
      )}
    </div>
  );
}

type Props = {
  runId: string;
  parentId: string | null;
  onClose: () => void;
  onDone: (state: FinishState) => void;
};

function FinishDrawer({ runId, parentId, onClose, onDone }: Props) {
  const [threads, setThreads] = useState<ReviewThread[]>([]);
  const [options, setOptions] = useState(DEFAULTS);
  useEffect(() => {
    let isCurrent = true;
    if (!parentId) return;
    // A follow-up answers the threads of the pull request its task opened.
    api
      .pullReview(parentId)
      .then((found) => isCurrent && setThreads(found.threads))
      .catch(() => undefined);
    // The follow-up's own answers fill the fields still empty; the person edits and sends.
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
  const id = useId();
  const [plan, setPlan] = useState<FinishPlan | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // What is on screen is what gets sent: any change asks for a new preview.
  const change = (next: Partial<FinishOptions>) => {
    setOptions((old) => ({ ...old, ...next }));
    setPlan(null);
  };
  const act = async () => {
    setBusy(true);
    setError(null);
    try {
      if (!plan) {
        setPlan(await api.previewFinish(runId, options));
      } else {
        const state = await api.finishRun(runId, options, plan.digest);
        toast(state.url ? "Pull request is open" : "Committed");
        onDone(state);
      }
    } catch (err) {
      setPlan(null);
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const check = (key: "close" | "push" | "open_pull" | "per_step", label: string) => (
    <label className="check">
      <input
        type="checkbox"
        checked={options[key] ?? false}
        onChange={(e) => change({ [key]: e.target.checked })}
      />
      <span className="check__label">{label}</span>
    </label>
  );

  return (
    <Drawer
      isOpen
      size="lg"
      title="Commit and open pull request"
      description="Nothing is sent until you have read the preview and confirmed it."
      onClose={onClose}
      onSubmit={() => void act()}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn btn--primary" disabled={busy} aria-busy={busy}>
            {busy ? "Working…" : !plan ? "Show preview" : plan.push ? "Send" : "Commit"}
          </button>
        </>
      }
    >
      {check("close", "This finishes the issue (Closes); otherwise it only refers to it")}
      {check("per_step", "One commit for each step of the task")}
      {check("push", "Push the branch")}
      {options.push && check("open_pull", "Open a pull request")}
      <div className="field">
        <label className="field__label" htmlFor={`${id}-message`}>
          Commit message
        </label>
        <input
          id={`${id}-message`}
          className="input"
          value={options.message}
          placeholder="From the repository's commit style"
          onChange={(e) => change({ message: e.target.value })}
        />
      </div>
      {options.push && (
        <div className="field">
          <label className="field__label" htmlFor={`${id}-comment`}>
            Comment on the issue (optional)
          </label>
          <textarea
            id={`${id}-comment`}
            className="textarea"
            value={options.comment}
            onChange={(e) => change({ comment: e.target.value })}
          />
        </div>
      )}
      {options.push &&
        threads.map((thread) => (
          <div className="field" key={thread.id}>
            <label className="field__label" htmlFor={`${id}-reply-${thread.id}`}>
              Reply to {thread.comments[0].author} on {thread.path}
            </label>
            <span className="field__hint">{thread.comments[0].body}</span>
            <textarea
              id={`${id}-reply-${thread.id}`}
              className="textarea"
              value={options.replies?.[thread.id] ?? ""}
              onChange={(e) =>
                change({ replies: { ...options.replies, [thread.id]: e.target.value } })
              }
            />
          </div>
        ))}
      {error && (
        <div className="notice notice--error" role="alert">
          {error}
        </div>
      )}
      {plan && <PlanPreview plan={plan} />}
    </Drawer>
  );
}

function cutNotes(plan: FinishPlan): string[] {
  const hidden = (total: number, shown: number, what: string) =>
    total > shown ? `${total - shown} more ${what} are not listed and are included.` : "";
  return [
    hidden(plan.file_count, plan.files.length, "files"),
    plan.commit_count === null
      ? `Earlier commits can't be listed: origin/${plan.base} can't be read in this folder.`
      : hidden(plan.commit_count, plan.commits.length, "commits"),
  ].filter(Boolean);
}

function PlanPreview({ plan }: { plan: FinishPlan }) {
  const extras = [
    plan.draft ? "draft" : "",
    plan.labels.length ? `labels ${plan.labels.join(", ")}` : "",
    plan.reviewers.length ? `reviewers ${plan.reviewers.join(", ")}` : "",
    plan.assignees.length ? `assignees ${plan.assignees.join(", ")}` : "",
  ].filter(Boolean);
  return (
    <section className="stack" aria-label="Preview">
      {plan.note && (
        <div className="notice" role="status">
          {plan.note}
        </div>
      )}
      <p className="field__hint">
        {plan.repo}: {plan.head} → {plan.base}
      </p>
      <h3 className="section-title">Commit</h3>
      {cutNotes(plan).map((note) => (
        <div key={note} className="notice" role="status">
          {note}
        </div>
      ))}
      {plan.steps?.map(([tree, message, files]) => (
        <div key={tree + message}>
          <p className="issue__text mono">{message}</p>
          <p className="field__hint mono">{files.join(", ")}</p>
        </div>
      ))}
      <p className="issue__text mono">{plan.files.length ? plan.message : "Already committed."}</p>
      <ul className="tool-list">
        {[...plan.commits, ...plan.files].map((line) => (
          <li key={line} className="mono">
            {line}
          </li>
        ))}
      </ul>
      {plan.open_pull && (
        <>
          <h3 className="section-title">Pull request</h3>
          <p className="issue__text">{plan.title}</p>
          <p className="issue__text mono">{plan.body}</p>
          {extras.length > 0 && <p className="field__hint">{extras.join(" · ")}</p>}
        </>
      )}
      {plan.replies?.length > 0 && (
        <>
          <h3 className="section-title">Replies</h3>
          {plan.replies.map(([thread, text]) => (
            <p key={thread} className="issue__text">
              {text}
            </p>
          ))}
        </>
      )}
      {plan.comment && (
        <>
          <h3 className="section-title">Comment on the issue</h3>
          <p className="issue__text">{plan.comment}</p>
        </>
      )}
    </section>
  );
}
