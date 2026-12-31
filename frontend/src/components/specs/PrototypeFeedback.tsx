import { useCallback, useId, useState, type FormEvent } from "react";
import { ArrowRight } from "lucide-react";
import { api } from "../../api/client";
import { routeHref } from "../../hooks/useHashRoute";
import { useResource } from "../../hooks/useResource";
import { confirmAction } from "../../lib/confirm";
import { forget, useKeptState } from "../../lib/persist";

/** Look at the prototype, say what you think, and it is thrown away. */
export function PrototypeFeedback({
  runId,
  keepAs,
  busy,
  onSend,
}: {
  runId: string;
  keepAs: string;
  busy: boolean;
  onSend: (feedback: string) => Promise<boolean>;
}) {
  const id = useId();
  const load = useCallback(() => api.getRun(runId), [runId]);
  const run = useResource(load, 5_000);
  const [text, setText] = useKeptState(keepAs, "");
  const [isMissing, setMissing] = useState(false);
  const status = run.data?.status;
  const isBuilding = status === "running" || status === "awaiting_approval";

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim()) {
      setMissing(true);
      return;
    }
    const confirmed = await confirmAction({
      message:
        "Save your reaction and delete the prototype? Its branch and anything changed on it are removed.",
      confirmLabel: "Discard prototype",
      tone: "danger",
    });
    if (confirmed && (await onSend(text))) forget(keepAs);
  };

  return (
    <div className="stack">
      <p className="spec-next__text" role="status">
        {status === "running" && "The prototype is being built. You can react once it is finished."}
        {status === "awaiting_approval" &&
          "The prototype task waits for your approval before it can go on."}
        {status === "failed" &&
          "The prototype task failed. Say what you wanted to see, or what to try instead."}
        {!isBuilding &&
          status !== "failed" &&
          "Open the prototype task to see what was built, then say what you think."}
      </p>
      <div className="form-actions">
        <a className="btn" href={routeHref.run(runId)}>
          Open the prototype task <ArrowRight size={16} aria-hidden />
        </a>
      </div>
      {!isBuilding && (
        <form className="stack" onSubmit={(event) => void submit(event)} noValidate>
          <div className="field">
            <label className="field__label" htmlFor={`${id}-reaction`}>
              What do you think of it?
            </label>
            <textarea dir="auto"
              id={`${id}-reaction`}
              className="textarea textarea--short"
              rows={3}
              maxLength={8000}
              value={text}
              aria-invalid={isMissing || undefined}
              aria-describedby={isMissing ? `${id}-error ${id}-hint` : `${id}-hint`}
              onChange={(event) => {
                setText(event.target.value);
                setMissing(false);
              }}
            />
            {isMissing && (
              <span className="field__error" id={`${id}-error`} role="alert">
                Say what you think first. It goes into the spec.
              </span>
            )}
            <span className="field__hint" id={`${id}-hint`}>
              Saving your reaction deletes the prototype branch and anything changed on it.
            </span>
          </div>
          <div className="form-actions">
            <button className="btn btn--primary" type="submit" disabled={busy}>
              Save and discard prototype
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
