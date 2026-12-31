import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Check } from "lucide-react";
import { useKeptState } from "../../lib/persist";

/** The owner's decision. It stays in view while the spec above it is read. */
export function SignOff({
  keepAs,
  progress,
  busy,
  onApprove,
  onReject,
}: {
  keepAs: string;
  /** What is going on, or what went wrong. */
  progress: ReactNode;
  busy: boolean;
  onApprove: () => unknown;
  onReject: (reason: string) => unknown;
}) {
  const id = useId();
  const [reason, setReason] = useKeptState(keepAs, "");
  const [isAsking, setAsking] = useState(reason !== "");
  const [isMissing, setMissing] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const wasAsking = useRef(isAsking);
  useEffect(() => {
    if (wasAsking.current !== isAsking) (isAsking ? field : opener).current?.focus();
    wasAsking.current = isAsking;
  }, [isAsking]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (reason.trim()) {
      onReject(reason);
      return;
    }
    setMissing(true);
    field.current?.focus();
  };

  if (!isAsking) {
    return (
      <div className="spec-decision">
        {progress}
        <button
          className="btn btn--approve"
          type="button"
          disabled={busy}
          onClick={() => void onApprove()}
        >
          <Check size={16} aria-hidden /> Approve spec and plan
        </button>
        <button
          ref={opener}
          className="btn"
          type="button"
          disabled={busy}
          onClick={() => setAsking(true)}
        >
          Ask for changes
        </button>
      </div>
    );
  }
  return (
    <form className="spec-decision" onSubmit={submit} noValidate>
      {progress}
      <div className="field">
        <label className="field__label" htmlFor={`${id}-reason`}>
          What should change?
        </label>
        <textarea dir="auto"
          ref={field}
          id={`${id}-reason`}
          className="textarea textarea--short"
          rows={2}
          maxLength={8000}
          value={reason}
          aria-invalid={isMissing || undefined}
          aria-describedby={isMissing ? `${id}-error` : undefined}
          onChange={(event) => {
            setReason(event.target.value);
            setMissing(false);
          }}
        />
        {isMissing && (
          <span className="field__error" id={`${id}-error`} role="alert">
            Say what should change first.
          </span>
        )}
      </div>
      <button className="btn btn--primary" type="submit" disabled={busy}>
        Send back
      </button>
      <button className="btn btn--ghost" type="button" onClick={() => setAsking(false)}>
        Cancel
      </button>
    </form>
  );
}
