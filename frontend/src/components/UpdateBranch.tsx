import { useState } from "react";
import { api, errorMessage } from "../api/client";
import type { BranchUpdate } from "../api/types";
import { navigate, routeHref } from "../hooks/useHashRoute";
import { toast } from "../lib/toast";

/** Merge the moved base into the pull request's branch, after saying what that will do. */
export function UpdateBranch({ runId }: { runId: string }) {
  const [plan, setPlan] = useState<BranchUpdate | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const step = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setPlan(null);
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  const check = () => step(async () => setPlan(await api.previewUpdate(runId)));
  const merge = (found: BranchUpdate) =>
    step(async () => {
      await api.updateBranch(runId, found.digest);
      setPlan(null);
      toast("Branch updated");
    });
  const resolve = (found: BranchUpdate) =>
    step(async () => {
      const run = await api.resolveConflicts(runId, found.digest);
      navigate(routeHref.run(run.id));
    });
  const abort = () =>
    step(async () => {
      await api.abortUpdate(runId);
      setPlan(null);
      toast("Merge abandoned");
    });

  const button = (label: string, action: () => void, primary = false) => (
    <button
      type="button"
      className={primary ? "btn btn--primary" : "btn"}
      disabled={busy}
      aria-busy={busy}
      onClick={action}
    >
      {label}
    </button>
  );

  return (
    <span className="form-actions">
      {!plan && button("Update branch", () => void check())}
      {plan && <span className="field__hint">{describe(plan)}</span>}
      {plan?.merging && button("Abandon the merge", () => void abort())}
      {plan && !plan.merging && plan.conflicts &&
        button("Resolve with an agent", () => void resolve(plan), true)}
      {plan && !plan.merging && !plan.conflicts && (plan.behind > 0 || plan.unpushed > 0) &&
        button("Merge and push", () => void merge(plan), true)}
      {error && (
        <span dir="auto" className="field__error" role="alert">
          {error}
        </span>
      )}
    </span>
  );
}

function describe(plan: BranchUpdate): string {
  if (plan.merging) return "A merge is waiting in the folder. Finish the task that resolves it.";
  if (!plan.behind && !plan.unpushed) return `${plan.branch} is up to date with ${plan.base}.`;
  if (plan.conflicts) return `${plan.base} moved on and conflicts with ${plan.branch}.`;
  return `${plan.behind} commits of ${plan.base} will be merged into ${plan.branch} and pushed.`;
}
