import { useEffect, useId, useState } from "react";
import { GitPullRequest } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { FinishOptions, FinishPlan, FinishState } from "../api/types";
import { toast } from "../lib/toast";
import { Drawer } from "./Drawer";

const DEFAULTS: FinishOptions = {
  close: true,
  message: "",
  push: true,
  open_pull: true,
  comment: "",
};

/** Commit, push and open the pull request of a finished issue task, after one preview. */
export function FinishTask({ runId }: { runId: string }) {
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
      {isOpen && (
        <FinishDrawer
          runId={runId}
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

type Props = { runId: string; onClose: () => void; onDone: (state: FinishState) => void };

function FinishDrawer({ runId, onClose, onDone }: Props) {
  const id = useId();
  const [options, setOptions] = useState(DEFAULTS);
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
  const check = (key: "close" | "push" | "open_pull", label: string) => (
    <label className="check">
      <input
        type="checkbox"
        checked={options[key]}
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
      {plan.comment && (
        <>
          <h3 className="section-title">Comment on the issue</h3>
          <p className="issue__text">{plan.comment}</p>
        </>
      )}
    </section>
  );
}
