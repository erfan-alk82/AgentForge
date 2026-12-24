import { useState } from "react";
import { api, errorMessage } from "../api/client";
import type { PrGranularity, Project } from "../api/types";
import { SaveRow, type SaveStatus } from "./ui/SaveRow";

const CHOICES: { value: PrGranularity; label: string; hint: string }[] = [
  { value: "task", label: "One per task", hint: "Each finished task gets its own." },
  {
    value: "spec",
    label: "One per spec",
    hint: "One for the whole spec, updated as its tasks finish.",
  },
];

/** How the project's finished work reaches GitHub. */
export function PullRequestSettings({
  project,
  onSaved,
}: {
  project: Project;
  onSaved: () => unknown;
}) {
  const stored = project.pr_granularity ?? "task";
  const [value, setValue] = useState<PrGranularity>(stored);
  const [status, setStatus] = useState<SaveStatus>("idle");
  const [error, setError] = useState<string | null>(null);

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setStatus("saving");
    try {
      await api.setPrGranularity(project.id, value);
      setStatus("saved");
      await onSaved();
    } catch (err) {
      setStatus("idle");
      setError(errorMessage(err));
    }
  };

  return (
    <section className="split" aria-labelledby="pulls-title">
      <div className="split__intro">
        <h3 className="panel__title" id="pulls-title">
          Pull requests
        </h3>
        <p className="field__hint">
          AgentForge writes the description from the checks, review and cost it recorded. You read
          it before it is sent.
        </p>
      </div>
      <form className="split__body panel stack" onSubmit={(event) => void save(event)}>
        <fieldset className="segmented" aria-describedby="pulls-hint">
          <legend className="field__label">Group by</legend>
          <div className="segmented__options">
            {CHOICES.map((choice) => (
              <label
                key={choice.value}
                className="segmented__option"
                data-checked={choice.value === value}
              >
                <input
                  type="radio"
                  name="pr-granularity"
                  value={choice.value}
                  checked={choice.value === value}
                  onChange={() => {
                    setValue(choice.value);
                    setStatus("idle");
                  }}
                />
                {choice.label}
              </label>
            ))}
          </div>
          <span className="field__hint" id="pulls-hint">
            {CHOICES.find((choice) => choice.value === value)?.hint}
          </span>
        </fieldset>
        {error && (
          <p className="field__error" role="alert">
            {error}
          </p>
        )}
        <SaveRow status={status} isDirty={value !== stored} label="Save grouping" />
      </form>
    </section>
  );
}
