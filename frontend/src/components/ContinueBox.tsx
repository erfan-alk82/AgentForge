import { useId, useState, type FormEvent } from "react";
import { CornerDownRight } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Run } from "../api/types";
import { navigate, routeHref } from "../hooks/useHashRoute";

type Props = { run: Run; onStarted: () => void };

/** Follow-up on a finished task: same folder, same agents, with this task as context. */
export function ContinueBox({ run, onStarted }: Props) {
  const id = useId();
  const [task, setTask] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isStarting, setStarting] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    // Ctrl+Enter gets here without the button, which is what is disabled while starting.
    if (isStarting) return;
    if (!task.trim()) {
      setError("Describe what to do next.");
      return;
    }
    setStarting(true);
    setError(null);
    try {
      const next = await api.createRun({
        task,
        provider_id: run.provider_id,
        mode: run.mode,
        workspace_id: null,
        agent_id: run.mode === "single" ? (run.agents[0]?.agent_id ?? null) : null,
        parent_run_id: run.id,
      });
      onStarted();
      navigate(routeHref.run(next.id));
    } catch (err) {
      setError(errorMessage(err));
      setStarting(false);
    }
  };

  return (
    <form className="continue" onSubmit={submit} noValidate>
      <label className="field__label" htmlFor={`${id}-next`}>
        <CornerDownRight size={14} aria-hidden /> Follow up on this task
      </label>
      <div className="continue__row">
        <textarea dir="auto"
          id={`${id}-next`}
          className="textarea textarea--short"
          value={task}
          onChange={(e) => {
            setTask(e.target.value);
            setError(null);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) void submit(e);
          }}
          placeholder="e.g. “Now add docstrings and a README section for it.”"
          aria-invalid={Boolean(error)}
          aria-describedby={`${id}-hint`}
        />
        <button type="submit" className="btn btn--primary" disabled={isStarting}>
          {isStarting ? "Starting…" : "Start follow-up"}
        </button>
      </div>
      <span className="field__hint" id={`${id}-hint`}>
        Runs in the same folder with the same agents. This task and its result are passed along as
        context.
      </span>
      {error && (
        <p className="field__error" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}
