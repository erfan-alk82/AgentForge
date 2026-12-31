import type { IssueWork as Work } from "../../api/types";
import { routeHref } from "../../hooks/useHashRoute";
import { showSpec, showTaskBoard } from "../../lib/specs";
import { PullStatus } from "../PullStatus";

/** What AgentForge already has for this issue, and what it suggests. */
export function IssueWork({ work }: { work: Work }) {
  const count = work.tasks.length + work.runs.length + work.specs.length;
  return (
    <section aria-label="In AgentForge">
      <p dir="auto" className="field__hint">{work.reason}</p>
      {count > 0 && (
        <ul className="tool-list">
          {work.specs.map((spec) => (
            <li key={spec.id}>
              <a href={routeHref.specs} onClick={() => showSpec(spec.id)}>
                Specification: {spec.title}
              </a>{" "}
              · {spec.status}
            </li>
          ))}
          {work.tasks
            .filter((task) => !task.run_id)
            .map((task) => (
              <li key={task.id}>
                <a href={routeHref.specs} onClick={showTaskBoard}>
                  On the task board
                </a>{" "}
                · {task.status}
              </li>
            ))}
          {work.runs.map((run) => (
            <li key={run.id}>
              <a dir="auto" href={routeHref.run(run.id)}>{run.task}</a> · {run.status}
              {run.status === "completed" && <PullStatus runId={run.id} />}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
