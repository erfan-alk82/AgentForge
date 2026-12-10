import { useEffect, useRef, useState } from "react";
import {
  Activity,
  BookMarked,
  Bot,
  Cable,
  FolderTree,
  MessageSquare,
  Plug,
  Plus,
  Search,
  Settings,
  ShieldCheck,
  Sparkles,
  Users,
  X,
  type LucideIcon,
} from "lucide-react";
import type { Run } from "../api/types";
import type { Resource } from "../hooks/useResource";
import { routeHref, type Route } from "../hooks/useHashRoute";
import { firstLine, relativeTime, STATUS_LABEL } from "../lib/format";
import { BrandMark } from "./BrandMark";

type NavItem = { route: Route["name"]; href: string; label: string; Icon: LucideIcon };

const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: "Work",
    items: [
      { route: "chat", href: routeHref.chat(), label: "Chat", Icon: MessageSquare },
      { route: "approvals", href: routeHref.approvals, label: "Approvals", Icon: ShieldCheck },
      { route: "workspaces", href: routeHref.workspaces, label: "Workspaces", Icon: FolderTree },
      { route: "memory", href: routeHref.memory, label: "Memory", Icon: BookMarked },
    ],
  },
  {
    label: "Build",
    items: [
      { route: "agents", href: routeHref.agents, label: "Agents & workflows", Icon: Bot },
      { route: "skills", href: routeHref.skills, label: "Skills", Icon: Sparkles },
      { route: "providers", href: routeHref.providers, label: "AI providers", Icon: Cable },
      { route: "integrations", href: routeHref.integrations, label: "Integrations", Icon: Plug },
      { route: "settings", href: routeHref.settings, label: "Settings", Icon: Settings },
    ],
  },
  {
    label: "Observe",
    items: [
      { route: "monitoring", href: routeHref.monitoring, label: "Monitoring", Icon: Activity },
    ],
  },
];

type Props = {
  route: Route;
  runs: Resource<Run[]>;
  isOpen: boolean;
  onClose: () => void;
};

export function Sidebar({ route, runs, isOpen, onClose }: Props) {
  const waiting = (runs.data ?? []).filter((r) => r.status === "awaiting_approval").length;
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
      <a className="btn btn--primary sidebar__new" href={routeHref.newTask}>
        <Plus size={16} aria-hidden /> New task
      </a>
      {NAV_GROUPS.map((group) => (
        <div key={group.label} className="sidebar__group">
          <h2 className="sidebar__section-label">{group.label}</h2>
          <div className="sidebar__nav">
            {group.items.map(({ route: name, href, label, Icon }) => (
              <a
                key={name}
                className="nav-item"
                href={href}
                aria-current={route.name === name ? "page" : undefined}
              >
                <Icon size={16} aria-hidden /> {label}
                {name === "approvals" && waiting > 0 && (
                  <span className="nav-item__count">
                    {waiting}
                    <span className="visually-hidden"> tasks waiting</span>
                  </span>
                )}
              </a>
            ))}
          </div>
        </div>
      ))}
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
