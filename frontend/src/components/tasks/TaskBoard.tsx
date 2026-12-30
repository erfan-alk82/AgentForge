import { useId, useState } from "react";
import type { ProjectTask, Spec } from "../../api/types";
import type { Resource } from "../../hooks/useResource";
import { TASK_COLUMNS, taskColumn } from "../../lib/tasks";
import { PullRequestDrawer } from "../PullRequestDrawer";
import { LoadError, LoadingState, StaleNotice } from "../States";
import { Select } from "../ui/Select";
import { TaskCard } from "./TaskCard";
import { useTaskActions } from "./useTaskActions";

/** Done work piles up; the rest is one press away. */
const DONE_SHOWN = 10;

/** The project's work, by whether it can be started. */
export function TaskBoard({
  tasks,
  specs,
  specId,
  onSpecChange,
  onOpenSpecs,
}: {
  tasks: Resource<ProjectTask[]>;
  specs: Spec[];
  /** Only this spec's tasks; empty for all. */
  specId: string;
  onSpecChange: (id: string) => void;
  onOpenSpecs: () => void;
}) {
  const id = useId();
  const actions = useTaskActions(tasks.reload);
  const [publishing, setPublishing] = useState<ProjectTask | null>(null);
  const [isAllDone, setAllDone] = useState(false);
  const all = Array.isArray(tasks.data) ? tasks.data : [];

  if (!tasks.data) {
    return tasks.error ? (
      <LoadError message={tasks.error} onRetry={tasks.reload} />
    ) : (
      <LoadingState label="Loading tasks…" />
    );
  }
  if (all.length === 0) {
    return (
      <div className="empty">
        <h2 className="empty__title">No tasks yet</h2>
        <p>Tasks come from the plan of a spec, or from GitHub issues. Approve a spec, and its tasks appear here.</p>
        <button type="button" className="btn btn--primary" onClick={onOpenSpecs}>
          Go to specs
        </button>
      </div>
    );
  }

  const planned = specs.filter((spec) => all.some((task) => task.spec_id === spec.id));
  const chosen = planned.some((spec) => spec.id === specId) ? specId : "";
  const list = chosen ? all.filter((task) => task.spec_id === chosen) : all;
  const byId = new Map(all.map((task) => [task.id, task]));
  const specById = new Map(specs.map((spec) => [spec.id, spec]));

  const waitsFor = (task: ProjectTask): string | undefined => {
    if (taskColumn(task) !== "waiting") return undefined;
    if (task.claimed_by) return `Held by ${task.claimed_by}`;
    const open = task.depends_on.filter((other) => byId.get(other)?.status !== "done");
    if (open.length > 0)
      return `After ${open.map((other) => byId.get(other)?.title ?? "another task").join(", ")}`;
    const spec = specById.get(task.spec_id);
    return spec && spec.status !== "approved" ? "Its spec needs sign-off again" : "Blocked";
  };

  return (
    <div className="board">
      {tasks.error && <StaleNotice onRetry={tasks.reload} />}
      {planned.length > 1 && (
        <div className="field board__filter">
          <label className="field__label" htmlFor={`${id}-spec`}>
            Spec
          </label>
          <Select
            id={`${id}-spec`}
            value={chosen}
            options={[
              { value: "", label: "All specs" },
              ...planned.map((spec) => ({ value: spec.id, label: spec.title })),
            ]}
            onChange={onSpecChange}
          />
        </div>
      )}
      <div className="board__columns">
        {TASK_COLUMNS.map((column) => {
          const rows = list.filter((task) => taskColumn(task) === column.id);
          const isCut = column.id === "done" && !isAllDone && rows.length > DONE_SHOWN;
          return (
            <section
              key={column.id}
              className="board__column"
              data-empty={rows.length === 0}
              aria-labelledby={`${id}-${column.id}`}
            >
              <h3 className="section-title board__title" id={`${id}-${column.id}`}>
                {column.title} <span className="count">{rows.length}</span>
              </h3>
              {rows.length === 0 ? (
                <p className="board__none">{column.empty}</p>
              ) : (
                <ul>
                  {(isCut ? rows.slice(-DONE_SHOWN) : rows).map((task) => (
                    <TaskCard
                      key={task.id}
                      task={task}
                      specTitle={
                        planned.length > 1 && !chosen
                          ? specById.get(task.spec_id)?.title
                          : undefined
                      }
                      waitsFor={waitsFor(task)}
                      actions={actions}
                      onPublish={() => setPublishing(task)}
                    />
                  ))}
                </ul>
              )}
              {isCut && (
                <button type="button" className="btn" onClick={() => setAllDone(true)}>
                  Show all {rows.length}
                </button>
              )}
            </section>
          );
        })}
      </div>
      {publishing && (
        <PullRequestDrawer
          task={publishing}
          onClose={() => setPublishing(null)}
          onPublished={tasks.reload}
        />
      )}
    </div>
  );
}
