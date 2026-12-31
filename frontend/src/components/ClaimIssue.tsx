import { useId, useState } from "react";
import { api, errorMessage } from "../api/client";
import type { IssueClaim, IssueClaimPlan } from "../api/types";
import { toast } from "../lib/toast";

const NOTHING: IssueClaim = { comment: "", assign: false, label: "" };

/** Tell others on the issue that work started. Everything is off until chosen. */
export function ClaimIssue({ repo, number }: { repo: string; number: number }) {
  const id = useId();
  const [claim, setClaim] = useState(NOTHING);
  const [plan, setPlan] = useState<IssueClaimPlan | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const isEmpty = !claim.comment.trim() && !claim.assign && !claim.label.trim();

  // What is previewed is what gets sent: any change asks for a new preview.
  const change = (next: Partial<IssueClaim>) => {
    setClaim({ ...claim, ...next });
    setPlan(null);
  };
  const act = async () => {
    setBusy(true);
    setError(null);
    try {
      if (!plan) {
        setPlan(await api.previewClaim(repo, number, claim));
      } else {
        await api.claimIssue(repo, number, claim, plan.digest);
        toast("Sent to the issue");
        setClaim(NOTHING);
        setPlan(null);
      }
    } catch (err) {
      setPlan(null);
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <details className="disclosure">
      <summary>Say on GitHub that work started</summary>
      <div className="stack">
        <div className="field">
          <label className="field__label" htmlFor={`${id}-comment`}>
            Comment
          </label>
          <textarea dir="auto"
            id={`${id}-comment`}
            className="textarea"
            placeholder="Working on this."
            value={claim.comment}
            onChange={(e) => change({ comment: e.target.value })}
          />
        </div>
        <label className="check">
          <input
            type="checkbox"
            checked={claim.assign}
            onChange={(e) => change({ assign: e.target.checked })}
          />
          <span className="check__label">Assign me</span>
        </label>
        <div className="field">
          <label className="field__label" htmlFor={`${id}-label`}>
            Add a label
          </label>
          <input dir="auto"
            id={`${id}-label`}
            className="input"
            value={claim.label}
            onChange={(e) => change({ label: e.target.value })}
          />
        </div>
        {error && (
          <div className="notice notice--error" role="alert">
            {error}
          </div>
        )}
        {plan && (
          <section className="notice" aria-label="Preview">
            <p>
              To {plan.repo}#{plan.number}:
            </p>
            {plan.comment && <p className="github-text">Comment: {plan.comment}</p>}
            {plan.assignee && <p>Assign {plan.assignee}</p>}
            {plan.label && <p>Label {plan.label}</p>}
          </section>
        )}
        <div className="form-actions">
          <button
            type="button"
            className="btn"
            disabled={busy || isEmpty}
            aria-busy={busy}
            onClick={() => void act()}
          >
            {plan ? "Send" : "Preview"}
          </button>
        </div>
      </div>
    </details>
  );
}
