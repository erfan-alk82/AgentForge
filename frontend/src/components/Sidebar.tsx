import { useEffect, useRef } from "react";
import { Cable, Plus, X } from "lucide-react";
import type { Run } from "../api/types";
import type { Resource } from "../hooks/useResource";
import { routeHref, type Route } from "../hooks/useHashRoute";
import { firstLine, relativeTime, STATUS_LABEL } from "../lib/format";
import { BrandMark } from "./BrandMark";

type Props = {
  route: Route;
  runs: Resource<Run[]>;
  isOpen: boolean;
  onClose: () => void;
};

export function Sidebar({ route, runs, isOpen, onClose }: Props) {
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!isOpen) return;
    closeRef.current?.focus();
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isOpen, onClose]);

  return (
    <nav id="sidebar" className="sidebar" data-open={isOpen} aria-label="Main">
      <div className="sidebar__head">
        <BrandMark />
        <button
          ref={closeRef}
          type="button"
          className="icon-btn sidebar__close"
          aria-label="Close navigation"
          onClick={onClose}
        >
          <X size={18} aria-hidden />
        </button>
      </div>
      <div className="sidebar__nav">
        <a
          className="nav-item"
          href={routeHref.newTask}
          aria-current={route.name === "new" ? "page" : undefined}
        >
          <Plus size={16} aria-hidden /> New task
        </a>
        <a
          className="nav-item"
          href={routeHref.providers}
          aria-current={route.name === "providers" ? "page" : undefined}
        >
          <Cable size={16} aria-hidden /> AI providers
        </a>
      </div>
      <h2 className="sidebar__section-label" id="runs-heading">
        Runs
      </h2>
      <RunList route={route} runs={runs} />
    </nav>
  );
}

function RunList({ route, runs }: { route: Route; runs: Resource<Run[]> }) {
  if (runs.loading && !runs.data) {
    return (
      <div className="sidebar__runs" aria-busy="true">
        <p className="sidebar__empty">Loading runs…</p>
      </div>
    );
  }
  if (runs.error && !runs.data) {
    return <p className="sidebar__empty">Couldn’t load runs. {runs.error}</p>;
  }
  if (!runs.data?.length) {
    return <p className="sidebar__empty">No runs yet. Start one with a task.</p>;
  }
  return (
    <ul className="sidebar__runs" aria-labelledby="runs-heading">
      {runs.data.map((run) => (
        <li key={run.id}>
          <a
            className="run-link"
            href={routeHref.run(run.id)}
            aria-current={route.name === "run" && route.runId === run.id ? "page" : undefined}
          >
            <span className="status-dot" data-status={run.status} aria-hidden />
            <span className="run-link__task">{firstLine(run.task)}</span>
            <span className="run-link__meta">
              <span className="visually-hidden">{STATUS_LABEL[run.status]}, </span>
              {run.status === "awaiting_approval" ? "Needs approval · " : ""}
              {relativeTime(run.created_at)}
            </span>
          </a>
        </li>
      ))}
    </ul>
  );
}
