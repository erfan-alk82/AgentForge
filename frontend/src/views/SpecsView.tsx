import { useCallback, useRef, useState } from "react";
import { FileText, ListChecks, Plus } from "lucide-react";
import { api } from "../api/client";
import { NewSpec } from "../components/specs/NewSpec";
import { SpecDetail } from "../components/specs/SpecDetail";
import { SpecList } from "../components/specs/SpecList";
import { LoadError, LoadingState, StaleNotice } from "../components/States";
import { TaskBoard } from "../components/tasks/TaskBoard";
import { tabProps } from "../components/ui/tabs";
import { useProjectEvents } from "../hooks/useProjectEvents";
import { useResource } from "../hooks/useResource";
import { useKeptState } from "../lib/persist";
import { SPEC_SELECTED_KEY, SPEC_TAB_KEY, type SpecTab } from "../lib/specs";

const TABS: readonly SpecTab[] = ["specs", "tasks"];
const TASK_POLL_MS = 10_000;

/** Runs after the next paint, when the changed layout is on the page. */
const afterPaint = (action: () => void) => void window.requestAnimationFrame(action);

/** From an idea to agreed work: the specs, and the tasks that came out of them. */
export function SpecsView() {
  const specs = useResource(api.listSpecs);
  const tasks = useResource(api.listTasks, TASK_POLL_MS);
  const reloadSpecs = specs.reload;
  const reloadTasks = tasks.reload;
  const reload = useCallback(
    async () => void (await Promise.all([reloadSpecs(), reloadTasks()])),
    [reloadSpecs, reloadTasks],
  );
  useProjectEvents(["spec."], reload);
  useProjectEvents(["task.", "run."], reloadTasks);

  const [tab, setTab] = useKeptState<SpecTab>(SPEC_TAB_KEY, "specs");
  const [selectedId, setSelectedId] = useKeptState<string | null>(SPEC_SELECTED_KEY, null);
  const [boardSpec, setBoardSpec] = useKeptState("specs.board", "");
  const [isComposing, setComposing] = useState(false);
  const pageRef = useRef<HTMLDivElement>(null);

  const list = Array.isArray(specs.data) ? specs.data : [];
  const taskList = Array.isArray(tasks.data) ? tasks.data : [];
  const selected = list.find((spec) => spec.id === selectedId) ?? null;
  const isFirst = list.length === 0;
  /** Where there is no room for both, whether the spec is shown instead of the list. */
  const isOpen = isFirst || isComposing || selected !== null;
  const counts: Record<SpecTab, number | undefined> = {
    specs: specs.data && list.length,
    tasks: tasks.data && taskList.length,
  };

  const focus = (selector: string) =>
    afterPaint(() => pageRef.current?.querySelector<HTMLElement>(selector)?.focus());

  const open = (id: string) => {
    setComposing(false);
    setSelectedId(id);
    // Beside the list the person keeps their place; where the spec replaces it, they move along.
    afterPaint(() => {
      const row = pageRef.current?.querySelector<HTMLElement>(`[data-spec="${id}"]`);
      if (row?.offsetParent === null) focus("#spec-title");
    });
  };
  const compose = () => {
    setSelectedId(null);
    setComposing(true);
    focus("[data-new-spec]");
  };
  const back = () => {
    const from = selectedId;
    setComposing(false);
    setSelectedId(null);
    focus(from ? `[data-spec="${from}"]` : ".spec-row");
  };

  return (
    <div className="page page--wide" ref={pageRef}>
      <header className="page__header">
        <div>
          <h1 className="page__title">Specs</h1>
          <p className="page__lede">Agree on what to build before anyone builds it.</p>
        </div>
        {tab === "specs" && !isFirst && (
          <button type="button" className="btn btn--primary specs-new"
            data-open={isOpen}
            onClick={compose}>
            <Plus size={16} aria-hidden /> New spec
          </button>
        )}
      </header>

      <div className="tabs" role="tablist" aria-label="Specs and tasks">
        {TABS.map((value) => (
          <button key={value} className="tabs__tab" {...tabProps(TABS, value, tab, setTab)}>
            {value === "specs" ? (
              <FileText size={16} aria-hidden />
            ) : (
              <ListChecks size={16} aria-hidden />
            )}
            {value === "specs" ? "Specs" : "Tasks"}
            {counts[value] !== undefined && <span className="count">{counts[value]}</span>}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === "tasks" ? (
          <TaskBoard
            tasks={tasks}
            specs={list}
            specId={boardSpec}
            onSpecChange={setBoardSpec}
            onOpenSpecs={() => setTab("specs")}
          />
        ) : (
          <>
            {!specs.data && specs.error && (
              <LoadError message={specs.error} onRetry={specs.reload} />
            )}
            {!specs.data && !specs.error && <LoadingState label="Loading specs…" />}
            {specs.data && specs.error && <StaleNotice onRetry={specs.reload} />}
            {specs.data && (
              <div
                className="specs-layout"
                data-empty={isFirst}
                data-open={isOpen}
              >
                {!isFirst && (
                  <SpecList specs={list} selectedId={selected?.id ?? null} onSelect={open} />
                )}
                <div className="specs-layout__main">
                  {selected ? (
                    <SpecDetail
                      key={selected.id}
                      spec={selected}
                      tasks={taskList.filter((task) => task.spec_id === selected.id)}
                      onChanged={reload}
                      onBack={back}
                      onOpenBoard={() => {
                        setBoardSpec(selected.id);
                        setTab("tasks");
                        focus("#tab-tasks");
                      }}
                    />
                  ) : (
                    <NewSpec
                      isFirst={isFirst}
                      onBack={back}
                      onCreated={async (spec) => {
                        await reload();
                        open(spec.id);
                        focus("#spec-title");
                      }}
                    />
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
