import { useEffect, useRef, useState } from "react";
import { Activity, Bot, Cable, FolderTree, Plug, Plus, Search, Users, X } from "lucide-react";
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
        <a
          className="nav-item"
          href={routeHref.workspaces}
          aria-current={route.name === "workspaces" ? "page" : undefined}
        >
          <FolderTree size={16} aria-hidden /> Workspaces
        </a>
        <a
          className="nav-item"
          href={routeHref.agents}
          aria-current={route.name === "agents" ? "page" : undefined}
        >
          <Bot size={16} aria-hidden /> Agents
        </a>
        <a
          className="nav-item"
          href={routeHref.integrations}
          aria-current={route.name === "integrations" ? "page" : undefined}
        >
          <Plug size={16} aria-hidden /> Integrations
        </a>
        <a
          className="nav-item"
          href={routeHref.monitoring}
          aria-current={route.name === "monitoring" ? "page" : undefined}
        >
          <Activity size={16} aria-hidden /> Monitoring
        </a>
      </div>
      <h2 className="sidebar__section-label" id="runs-heading">
        Runs
      </h2>
      <RunList route={route} runs={runs} />
    </nav>
  );
}

const SEARCH_MIN_RUNS = 6;

function RunList({ route, runs }: { route: Route; runs: Resource<Run[]> }) {
  const [query, setQuery] = useState("");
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
  const all = runs.data ?? [];
  if (all.length === 0) {
    return <p className="sidebar__empty">No runs yet. Start one with a task.</p>;
  }
  const needle = query.trim().toLowerCase();
  const shown = needle ? all.filter((run) => run.task.toLowerCase().includes(needle)) : all;
  return (
    <>
      {all.length >= SEARCH_MIN_RUNS && (
        <div className="sidebar__search">
          <Search size={14} aria-hidden />
          <label className="visually-hidden" htmlFor="run-search">
            Search runs
          </label>
          <input
            id="run-search"
            type="search"
            className="sidebar__search-input"
            placeholder="Search runs"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
      )}
      {shown.length === 0 ? (
        <p className="sidebar__empty" role="status">
          No runs match “{query}”.
        </p>
      ) : (
        <ul className="sidebar__runs" aria-labelledby="runs-heading">
          {shown.map((run) => (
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
                  {run.mode === "team" && (
                    <>
                      <Users size={11} aria-hidden /> Team ·{" "}
                    </>
                  )}
                  {run.status === "awaiting_approval" ? "Needs approval · " : ""}
                  {relativeTime(run.created_at)}
                </span>
              </a>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
