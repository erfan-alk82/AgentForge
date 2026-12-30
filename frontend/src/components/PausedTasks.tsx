import { useState } from "react";
import { Pause, Play } from "lucide-react";
import { api } from "../api/client";
import type { Run } from "../api/types";
import { navigate, routeHref } from "../hooks/useHashRoute";
import { useProjectEvents } from "../hooks/useProjectEvents";
import { useResource } from "../hooks/useResource";
import { firstLine } from "../lib/format";
import { pauseReason } from "../lib/pause";
import { ContinueDrawer } from "./ContinueDrawer";
import { LoadError } from "./States";

/** Tasks waiting for a person or for time, listed beside the approvals. */
export function PausedTasks() {
  const runs = useResource(api.listRuns);
  const [continuing, setContinuing] = useState<Run | null>(null);
  useProjectEvents(["run."], runs.reload);
  const paused = (runs.data ?? []).filter((run) => run.paused);

  if (runs.error && !runs.data) {
    return <LoadError message={`Couldn’t load paused tasks. ${runs.error}`} onRetry={runs.reload} />;
  }
  if (paused.length === 0) return null;
  return (
    <section className="paused" aria-labelledby="paused-title">
      <h2 className="section-title" id="paused-title">
        Paused tasks
      </h2>
      <ul className="paused__list">
        {paused.map((run) => (
          <li key={run.id} className="paused__item">
            <Pause size={16} aria-hidden />
            <div className="paused__text">
              <a href={routeHref.run(run.id)}>{firstLine(run.task)}</a>
              <span className="field__hint">{pauseReason(run.paused!)}</span>
            </div>
            <button
              type="button"
              className="btn"
              aria-label={`Continue ${firstLine(run.task)}`}
              onClick={() => setContinuing(run)}
            >
              <Play size={14} aria-hidden /> Continue
            </button>
          </li>
        ))}
      </ul>
      {continuing && (
        <ContinueDrawer
          run={continuing}
          onClose={() => setContinuing(null)}
          onContinued={(next) => navigate(routeHref.run(next.id))}
        />
      )}
    </section>
  );
}
