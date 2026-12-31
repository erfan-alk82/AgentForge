import { useState, type FormEvent } from "react";
import { Pause } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { PausePolicy } from "../api/types";
import { useResource } from "../hooks/useResource";
import { LoadError, LoadingState } from "./States";
import { NumberField, numberProblem } from "./ui/NumberField";
import { SaveRow, type SaveStatus } from "./ui/SaveRow";

const ATTEMPTS = { min: 1, max: 20 };
const HOURS = { min: 1, max: 168 };

/** Whether tasks wait when a provider is unavailable, and continue by themselves. */
export function PausePanel() {
  const stored = useResource(api.getPausePolicy);
  return (
    <section className="split" aria-labelledby="pause-title">
      <div className="split__intro">
        <h3 className="panel__title" id="pause-title">
          <Pause size={16} aria-hidden /> Paused tasks
        </h3>
        <p className="field__hint">
          A task that stops for a quota, a budget, a sign-in, an outage or its step limit waits for
          you instead of failing.
        </p>
      </div>
      {stored.data ? (
        <PauseForm stored={stored.data} onSaved={stored.reload} />
      ) : (
        <div className="split__body panel">
          {stored.error ? (
            <LoadError message={stored.error} onRetry={stored.reload} />
          ) : (
            <LoadingState label="Loading the pause settings" rows={2} />
          )}
        </div>
      )}
    </section>
  );
}

type FormProps = { stored: PausePolicy; onSaved: () => Promise<void> };
type Draft = Omit<PausePolicy, "max_attempts" | "max_hours"> & {
  max_attempts: number | null;
  max_hours: number | null;
};

function PauseForm({ stored, onSaved }: FormProps) {
  const [draft, setDraft] = useState<Draft>(stored);
  const [status, setStatus] = useState<SaveStatus>("idle");
  const [error, setError] = useState<string | null>(null);

  const change = (next: Partial<Draft>) => {
    setDraft((old) => ({ ...old, ...next }));
    setStatus("idle");
    setError(null);
  };
  const save = async (event: FormEvent) => {
    event.preventDefault();
    const { max_attempts, max_hours } = draft;
    if (numberProblem(max_attempts, ATTEMPTS) || numberProblem(max_hours, HOURS)) {
      setError("Correct the numbers before saving.");
      return;
    }
    setStatus("saving");
    setError(null);
    try {
      await api.setPausePolicy(draft as PausePolicy);
      await onSaved();
      setStatus("saved");
    } catch (err) {
      setError(errorMessage(err));
      setStatus("idle");
    }
  };

  return (
    <form className="split__body panel stack" noValidate onSubmit={(event) => void save(event)}>
      <label className="check">
        <input
          type="checkbox"
          checked={draft.enabled}
          onChange={(e) => change({ enabled: e.target.checked })}
        />
        <span className="check__label">Pause tasks instead of failing them</span>
      </label>
      {draft.enabled && (
        <label className="check">
          <input
            type="checkbox"
            checked={draft.auto_continue}
            aria-describedby="pause-auto-hint"
            onChange={(e) => change({ auto_continue: e.target.checked })}
          />
          <span className="check__label">Continue by itself when the provider is back</span>
          <span className="check__hint" id="pause-auto-hint">
            Only after a quota or an outage, and never past a budget.
          </span>
        </label>
      )}
      {draft.enabled && draft.auto_continue && (
        <div className="field-pair">
          <NumberField
            label="Times to try"
            value={draft.max_attempts}
            onChange={(max_attempts) => change({ max_attempts })}
            {...ATTEMPTS}
          />
          <NumberField
            label="Give up after (hours)"
            value={draft.max_hours}
            onChange={(max_hours) => change({ max_hours })}
            {...HOURS}
          />
        </div>
      )}
      {error && (
        <p dir="auto" className="field__error" role="alert">
          {error}
        </p>
      )}
      <SaveRow
        status={status}
        isDirty={JSON.stringify(draft) !== JSON.stringify(stored)}
        label="Save pause settings"
      />
    </form>
  );
}
