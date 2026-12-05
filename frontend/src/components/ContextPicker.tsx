import { useId } from "react";
import { Link2 } from "lucide-react";
import type { Run } from "../api/types";
import { firstLine, relativeTime } from "../lib/format";

const MAX_CONTEXT = 5;
const SHOWN_RUNS = 12;

type Props = {
  runs: readonly Run[];
  value: readonly string[];
  onChange: (ids: string[]) => void;
};

/** Attach finished tasks as background context for a new task. */
export function ContextPicker({ runs, value, onChange }: Props) {
  const id = useId();
  const finished = runs.filter((r) => r.status === "completed" || r.status === "failed").slice(0, SHOWN_RUNS);
  if (finished.length === 0) return null;
  const isFull = value.length >= MAX_CONTEXT;

  const toggle = (runId: string) =>
    onChange(value.includes(runId) ? value.filter((v) => v !== runId) : [...value, runId]);

  return (
    <details className="context-picker" open={value.length > 0}>
      <summary>
        <Link2 size={14} aria-hidden /> Add context from earlier tasks
        {value.length > 0 && <span className="badge badge--quiet">{value.length} selected</span>}
      </summary>
      <fieldset className="context-picker__list" aria-describedby={`${id}-hint`}>
        <legend className="visually-hidden">Earlier tasks</legend>
        <span className="field__hint" id={`${id}-hint`}>
          Their task and outcome are given to the agents as background. Up to {MAX_CONTEXT}.
        </span>
        {finished.map((run) => {
          const checked = value.includes(run.id);
          return (
            <label key={run.id} className="toolset__item" data-disabled={!checked && isFull}>
              <input type="checkbox" checked={checked} disabled={!checked && isFull} onChange={() => toggle(run.id)} />
              <span className="context-picker__task">{firstLine(run.task)}</span>
              <span className="field__hint">
                {run.status} · {relativeTime(run.created_at)}
              </span>
            </label>
          );
        })}
      </fieldset>
    </details>
  );
}
