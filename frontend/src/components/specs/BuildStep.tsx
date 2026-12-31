import { ArrowRight, Hammer } from "lucide-react";
import type { ProjectTask } from "../../api/types";
import { confirmAction } from "../../lib/confirm";
import { taskState } from "../../lib/tasks";

/** An approved spec: give it to a team as a whole, or follow its planned tasks. */
export function BuildStep({
  tasks,
  busy,
  onStart,
  onOpenBoard,
}: {
  tasks: ProjectTask[];
  busy: boolean;
  onStart: () => unknown;
  onOpenBoard: () => void;
}) {
  const isBegun = tasks.some((task) => task.status !== "todo");

  const start = async () => {
    if (isBegun) {
      const confirmed = await confirmAction({
        message:
          "Some planned tasks are already started or done. Start one more task that builds the whole spec?",
        confirmLabel: "Start the work",
      });
      if (!confirmed) return;
    }
    onStart();
  };

  return (
    <div className="stack">
      <p className="spec-next__text">
        Give the whole spec to a team in one task
        {tasks.length > 0 && ", or start the planned tasks one by one on the task board"}.
      </p>
      {tasks.length > 0 && (
        <ul className="spec-tasks" aria-label="Planned tasks">
          {tasks.map((task) => {
            const state = taskState(task);
            return (
              <li key={task.id}>
                <span dir="auto">{task.title}</span>
                <span dir="auto" className="badge" data-status={state.tone}>
                  {state.label}
                </span>
              </li>
            );
          })}
        </ul>
      )}
      <div className="form-actions">
        <button
          className={isBegun ? "btn" : "btn btn--primary"}
          type="button"
          disabled={busy}
          onClick={() => void start()}
        >
          <Hammer size={16} aria-hidden /> Start the work
        </button>
        {tasks.length > 0 && (
          <button
            className={isBegun ? "btn btn--primary" : "btn"}
            type="button"
            onClick={onOpenBoard}
          >
            Open the task board <ArrowRight size={16} aria-hidden />
          </button>
        )}
      </div>
    </div>
  );
}
