import { useState } from "react";
import { api, errorMessage } from "../api/client";
import type { MergePolicy, PrGranularity, Project } from "../api/types";
import { SaveRow, type SaveStatus } from "./ui/SaveRow";

const CHOICES: { value: PrGranularity; label: string; hint: string }[] = [
  { value: "task", label: "One per task", hint: "Each finished task gets its own." },
  {
    value: "spec",
    label: "One per spec",
    hint: "One for the whole spec, updated as its tasks finish.",
  },
];

const ATTEMPTS = [0, 1, 2, 3];

const MERGE: { value: MergePolicy; label: string; hint: string }[] = [
  { value: "manual", label: "By hand", hint: "Nothing is merged without you." },
  {
    value: "low_risk",
    label: "Low-risk automatically",
    hint: "Small changes with passing checks are merged. Protected paths always wait.",
  },
];

const toPaths = (text: string) =>
  text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);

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
  const storedAttempts = project.ci_fix_attempts ?? 0;
  const [attempts, setAttempts] = useState(storedAttempts);
  // A number set through the API stays visible as its own choice.
  const choices = [...new Set([...ATTEMPTS, storedAttempts])];
  const storedPolicy = project.merge_policy ?? "manual";
  const [policy, setPolicy] = useState<MergePolicy>(storedPolicy);
  const storedPaths = (project.protected_paths ?? []).join("\n");
  const [paths, setPaths] = useState(storedPaths);
  const [status, setStatus] = useState<SaveStatus>("idle");
  const [error, setError] = useState<string | null>(null);

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setStatus("saving");
    try {
      await api.setPullRequestSettings(project.id, {
        pr_granularity: value,
        ci_fix_attempts: attempts,
        merge_policy: policy,
        protected_paths: toPaths(paths),
      });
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
        <fieldset className="segmented" aria-describedby="ci-hint">
          <legend className="field__label">Fix failing checks</legend>
          <div className="segmented__options">
            {choices.map((choice) => (
              <label
                key={choice}
                className="segmented__option"
                data-checked={choice === attempts}
              >
                <input
                  type="radio"
                  name="ci-fix-attempts"
                  value={choice}
                  checked={choice === attempts}
                  onChange={() => {
                    setAttempts(choice);
                    setStatus("idle");
                  }}
                />
                {choice === 0 ? "Off" : choice === 1 ? "1 try" : `${choice} tries`}
              </label>
            ))}
          </div>
          <span className="field__hint" id="ci-hint">
            {attempts === 0
              ? "AgentForge does not watch the checks."
              : "A worker gets the failing output. Pushing its fix still needs approval."}
          </span>
        </fieldset>
        <fieldset className="segmented" aria-describedby="merge-hint">
          <legend className="field__label">Merge</legend>
          <div className="segmented__options">
            {MERGE.map((choice) => (
              <label
                key={choice.value}
                className="segmented__option"
                data-checked={choice.value === policy}
              >
                <input
                  type="radio"
                  name="merge-policy"
                  value={choice.value}
                  checked={choice.value === policy}
                  onChange={() => {
                    setPolicy(choice.value);
                    setStatus("idle");
                  }}
                />
                {choice.label}
              </label>
            ))}
          </div>
          <span className="field__hint" id="merge-hint">
            {MERGE.find((choice) => choice.value === policy)?.hint}
          </span>
        </fieldset>
        {policy !== "manual" && (
          <label className="field">
            <span className="field__label">Also protect these paths</span>
            <textarea
              rows={3}
              value={paths}
              placeholder="src/billing"
              onChange={(event) => {
                setPaths(event.target.value);
                setStatus("idle");
              }}
            />
          </label>
        )}
        {error && (
          <p dir="auto" className="field__error" role="alert">
            {error}
          </p>
        )}
        <SaveRow
          status={status}
          isDirty={
            value !== stored ||
            attempts !== storedAttempts ||
            policy !== storedPolicy ||
            paths !== storedPaths
          }
          label="Save pull requests"
        />
      </form>
    </section>
  );
}
