import { useState } from "react";
import { api, errorMessage } from "../api/client";
import type { ProjectTask } from "../api/types";
import { routeHref } from "../hooks/useHashRoute";
import { useProjectEvents } from "../hooks/useProjectEvents";
import { useResource } from "../hooks/useResource";

const COLUMNS: { title: string; of: (task: ProjectTask) => boolean }[] = [
  { title: "Ready", of: (task) => task.status === "todo" && task.ready },
  { title: "In progress", of: (task) => task.status === "in_progress" },
  { title: "Held", of: (task) => task.status === "todo" && !task.ready && !!task.claimed_by },
  { title: "Blocked", of: (task) => task.status === "todo" && !task.ready && !task.claimed_by },
  { title: "Done", of: (task) => task.status === "done" },
];

/** The project's work, by whether it can be started. */
export function TaskBoard() {
  const tasks = useResource(api.listTasks, 10_000);
  useProjectEvents(["task.", "run.", "spec."], tasks.reload);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const list = Array.isArray(tasks.data) ? tasks.data : [];
  const titles = new Map(list.map((task) => [task.id, task.title]));
  if (list.length === 0) return null;

  const act = async (id: string, action: (taskId: string) => Promise<unknown>) => {
    setError(null);
    setBusy(id);
    try {
      await action(id);
      await tasks.reload();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  return (
    <section className="panel stack" aria-labelledby="tasks-title">
      <h2 className="panel__title" id="tasks-title">
        Project tasks
      </h2>
      {error && (
        <p className="field__error" role="alert">
          {error}
        </p>
      )}
      {COLUMNS.map((column) => {
        const rows = list.filter(column.of);
        if (rows.length === 0) return null;
        return (
          <div className="stack" key={column.title}>
            <h3>{column.title}</h3>
            <ul className="stack">
              {rows.map((task) => (
                <li key={task.id}>
                  <strong>{task.title}</strong>{" "}
                  {task.tier && task.tier !== "default" && (
                    <span className="field__hint">
                      {task.tier} tier{task.tier_reason ? `: ${task.tier_reason}` : ""}
                    </span>
                  )}{" "}
                  {task.status === "todo" && !task.ready && task.depends_on.length > 0 && (
                    <span className="field__hint">
                      after {task.depends_on.map((id) => titles.get(id) ?? "another task").join(", ")}
                    </span>
                  )}{" "}
                  {task.run_id && <a href={routeHref.run(task.run_id)}>Open task</a>}
                  {task.claimed_by && (
                    <>
                      <span className="field__hint">held by {task.claimed_by}</span>{" "}
                      {task.status === "todo" && (
                        <button
                          className="btn"
                          type="button"
                          disabled={busy !== null}
                          onClick={() => void act(task.id, api.releaseTask)}
                        >
                          Release
                        </button>
                      )}
                    </>
                  )}
                  {task.status === "todo" && task.ready && (
                    <button
                      className="btn"
                      type="button"
                      disabled={busy !== null}
                      onClick={() => void act(task.id, api.startTask)}
                    >
                      {busy === task.id ? "Starting…" : "Start"}
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </section>
  );
}
