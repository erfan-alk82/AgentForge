import { Pause } from "lucide-react";
import { api } from "../api/client";
import { useProjectEvents } from "../hooks/useProjectEvents";
import { useResource } from "../hooks/useResource";
import { routeHref } from "../hooks/useHashRoute";
import { pauseReason } from "../lib/pause";

/** Tasks waiting for a person or for time, listed beside the approvals. */
export function PausedTasks() {
  const runs = useResource(api.listRuns);
  useProjectEvents(["run."], runs.reload);
  const paused = (runs.data ?? []).filter((run) => run.paused);
  if (paused.length === 0) return null;
  return (
    <section aria-labelledby="paused-title">
      <h2 className="section-title" id="paused-title">
        Paused tasks
      </h2>
      <ul className="package-results">
        {paused.map((run) => (
          <li key={run.id}>
            <Pause size={15} aria-hidden />
            <span>
              <a href={routeHref.run(run.id)}>{run.task}</a> — {pauseReason(run.paused!)}. Open it
              to continue or stop.
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
