import { useEffect, useState } from "react";
import { Pause } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { PausePolicy } from "../api/types";
import { useResource } from "../hooks/useResource";
import { LoadError, LoadingState } from "./States";
import { SaveRow, type SaveStatus } from "./ui/SaveRow";

/** Whether tasks wait when a provider is unavailable, and continue by themselves. */
export function PausePanel() {
  const stored = useResource(api.getPausePolicy);
  const [draft, setDraft] = useState<PausePolicy | null>(null);
  const [status, setStatus] = useState<SaveStatus>("idle");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (stored.data && draft === null) setDraft(stored.data);
  }, [stored.data, draft]);

  const change = (next: Partial<PausePolicy>) => {
    setDraft((old) => (old ? { ...old, ...next } : old));
    setStatus("idle");
  };
  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!draft) return;
    setStatus("saving");
    setError(null);
    try {
      await api.setPausePolicy(draft);
      await stored.reload();
      setStatus("saved");
    } catch (err) {
      setError(errorMessage(err));
      setStatus("idle");
    }
  };
  const box = (key: "enabled" | "auto_continue", label: string) => (
    <label className="check">
      <input
        type="checkbox"
        checked={draft![key]}
        onChange={(e) => change({ [key]: e.target.checked })}
      />
      <span className="check__label">{label}</span>
    </label>
  );
  const number = (key: "max_attempts" | "max_hours", label: string, max: number) => (
    <label className="field">
      <span className="field__label">{label}</span>
      <input
        className="input"
        type="number"
        min={1}
        max={max}
        value={draft![key]}
        onChange={(e) => change({ [key]: Number(e.target.value) })}
      />
    </label>
  );

  return (
    <section className="split" aria-labelledby="pause-title">
      <div className="split__intro">
        <h3 className="panel__title" id="pause-title">
          <Pause size={16} aria-hidden /> Paused tasks
        </h3>
        <p className="field__hint">
          A task that stops for a quota, budget, sign-in, outage or step limit waits for you
          instead of only failing. Continuing by itself is only for quotas and outages, and never
          goes past a budget.
        </p>
      </div>
      <form className="split__body panel stack" onSubmit={(event) => void save(event)}>
        {stored.error && !stored.data && (
          <LoadError message={stored.error} onRetry={stored.reload} />
        )}
        {draft ? (
          <>
            {box("enabled", "Pause tasks that a person or time can fix")}
            {box("auto_continue", "Continue by itself when the provider is back")}
            {draft.auto_continue && (
              <>
                {number("max_attempts", "Most attempts", 20)}
                {number("max_hours", "Give up after (hours)", 168)}
              </>
            )}
          </>
        ) : (
          !stored.error && <LoadingState label="Loading…" />
        )}
        {error && (
          <p className="field__error" role="alert">
            {error}
          </p>
        )}
        <SaveRow
          status={status}
          isDirty={Boolean(draft && JSON.stringify(draft) !== JSON.stringify(stored.data))}
          label="Save"
          savedMessage="Saved."
        />
      </form>
    </section>
  );
}
