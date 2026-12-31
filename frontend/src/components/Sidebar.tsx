import { useEffect, useRef, useState } from "react";
import { ChevronDown, PanelLeftClose, PanelLeftOpen, Plus, Search, Users, X } from "lucide-react";
import type { Run } from "../api/types";
import type { Resource } from "../hooks/useResource";
import { routeHref, type Route } from "../hooks/useHashRoute";
import { firstLine, relativeTime, runState } from "../lib/format";
import { FOOTER_NAV, NAV_GROUPS, PRIMARY_NAV, type NavGroup, type NavItem } from "../lib/nav";
import { BrandMark } from "./BrandMark";
import { ClearButton } from "./ui/ClearButton";

type Props = {
  route: Route;
  runs: Resource<Run[]>;
  isOpen: boolean;
  isCollapsed: boolean;
  onToggleCollapsed: () => void;
  onClose: () => void;
};

/**
 * Three fixed zones: brand and primary action on top, navigation and recent tasks
 * in a scrolling middle, and the occasional pages pinned to the bottom.
 * On desktop it can collapse to an icon rail; on small screens it is a drawer.
 */
export function Sidebar({ route, runs, isOpen, isCollapsed, onToggleCollapsed, onClose }: Props) {
  const waiting = (runs.data ?? []).filter(
    (r) => r.status === "awaiting_approval" || r.paused,
  ).length;
  const closeRef = useRef<HTMLButtonElement>(null);

  // Focus moves into the drawer when it opens, and back to where it was when it closes.
  useEffect(() => {
    if (!isOpen) return;
    const opener = document.activeElement;
    closeRef.current?.focus();
    return () => {
      // After the commit, so the page behind is no longer inert.
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
    };
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isOpen, onClose]);

  const link = (item: NavItem) => (
    <NavLink
      key={item.route}
      item={item}
      isCurrent={route.name === item.route}
      count={item.route === "approvals" ? waiting : 0}
    />
  );

  return (
    <nav id="sidebar" className="sidebar" data-open={isOpen} aria-label="Main">
      <div className="sidebar__head">
        <BrandMark />
        <button
          type="button"
          className="icon-btn sidebar__collapse"
          aria-label={isCollapsed ? "Expand sidebar" : "Collapse sidebar"}
          title={isCollapsed ? "Expand sidebar" : "Collapse sidebar"}
          onClick={onToggleCollapsed}
        >
          {isCollapsed ? (
            <PanelLeftOpen size={18} aria-hidden />
          ) : (
            <PanelLeftClose size={18} aria-hidden />
          )}
        </button>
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
      <a className="btn btn--primary sidebar__new" href={routeHref.newTask} title="New task">
        <Plus size={16} aria-hidden /> <span className="sidebar__label">New task</span>
      </a>
      <div className="sidebar__scroll">
        <div className="sidebar__nav">{PRIMARY_NAV.map(link)}</div>
        {NAV_GROUPS.map((group) => (
          <Group key={group.id} group={group} route={route} renderItem={link} />
        ))}
        <div className="sidebar__tasks">
          <h2 className="sidebar__section-label" id="runs-heading">
            Recent tasks
          </h2>
          <RunList route={route} runs={runs} />
        </div>
      </div>
      <div className="sidebar__foot sidebar__nav">{FOOTER_NAV.map(link)}</div>
    </nav>
  );
}

function NavLink({ item, isCurrent, count }: { item: NavItem; isCurrent: boolean; count: number }) {
  const { Icon } = item;
  return (
    <a
      className="nav-item"
      href={item.href}
      title={item.label}
      aria-current={isCurrent ? "page" : undefined}
    >
      <Icon size={16} aria-hidden /> <span dir="auto" className="sidebar__label">{item.label}</span>
      {count > 0 && (
        <span className="nav-item__count">
          {count}
          <span dir="auto" className="visually-hidden">
            {count === 1 ? " task waiting" : " tasks waiting"}
          </span>
        </span>
      )}
    </a>
  );
}

function Group({
  group,
  route,
  renderItem,
}: {
  group: NavGroup;
  route: Route;
  renderItem: (item: NavItem) => React.ReactNode;
}) {
  const [isOpen, setOpen] = useState(true);
  const holdsCurrent = group.items.some((item) => item.route === route.name);
  // The group with the current page never hides it.
  const isExpanded = isOpen || holdsCurrent;
  const id = `nav-group-${group.id}`;
  return (
    <div className="sidebar__group" data-expanded={isExpanded}>
      <h2 className="sidebar__group-title">
        <button
          type="button"
          className="sidebar__group-toggle"
          aria-expanded={isExpanded}
          aria-controls={id}
          disabled={holdsCurrent}
          onClick={() => setOpen(!isOpen)}
        >
          {group.label}
          <ChevronDown size={14} aria-hidden />
        </button>
      </h2>
      <div className="sidebar__nav" id={id}>
        {group.items.map(renderItem)}
      </div>
    </div>
  );
}

const SEARCH_MIN_RUNS = 6;

function RunList({ route, runs }: { route: Route; runs: Resource<Run[]> }) {
  const [query, setQuery] = useState("");
  if (runs.loading && !runs.data) {
    return (
      <p className="sidebar__empty" aria-busy="true">
        Loading tasks…
      </p>
    );
  }
  const retry = (
    <button type="button" className="btn btn--ghost" onClick={() => void runs.reload()}>
      Try again
    </button>
  );
  if (runs.error && !runs.data) {
    return (
      <div className="sidebar__empty" role="status">
        Couldn’t load tasks. {runs.error} {retry}
      </div>
    );
  }
  const all = runs.data ?? [];
  if (all.length === 0) {
    return <p className="sidebar__empty">No tasks yet.</p>;
  }
  const needle = query.trim().toLowerCase();
  const shown = needle ? all.filter((run) => run.task.toLowerCase().includes(needle)) : all;
  return (
    <>
      {runs.error && (
        <div className="sidebar__empty" role="status">
          This list may be out of date. {retry}
        </div>
      )}
      {all.length >= SEARCH_MIN_RUNS && (
        <div className="sidebar__search">
          <Search size={14} aria-hidden />
          <label className="visually-hidden" htmlFor="run-search">
            Search tasks
          </label>
          <input
            id="run-search"
            type="search"
            className="sidebar__search-input"
            placeholder="Search tasks"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <ClearButton value={query} onClear={() => setQuery("")} />
        </div>
      )}
      {shown.length === 0 ? (
        <p className="sidebar__empty" role="status">
          No tasks match “{query}”.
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
                <span className="status-dot" data-status={runState(run).tone} aria-hidden />
                <span dir="auto" className="run-link__task">{firstLine(run.task)}</span>
                <span className="run-link__meta">
                  <span className="visually-hidden">{runState(run).label}, </span>
                  {run.mode === "team" && (
                    <>
                      <Users size={11} aria-hidden /> Team ·{" "}
                    </>
                  )}
                  {(run.status === "awaiting_approval" || run.paused) && `${runState(run).label} · `}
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
