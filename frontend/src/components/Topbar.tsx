import { useEffect } from "react";
import { Menu, ShieldAlert } from "lucide-react";
import type { Run } from "../api/types";
import { routeHref, type Route } from "../hooks/useHashRoute";
import { firstLine } from "../lib/format";
import { BrandMark } from "./BrandMark";
import { ThemeSwitch } from "./ThemeSwitch";

const SECTION: Record<Route["name"], string> = {
  new: "New task",
  run: "Task",
  workspaces: "Workspaces",
  agents: "Agents & workflows",
  skills: "Skills",
  memory: "Memory",
  chat: "Chat",
  settings: "Settings",
  approvals: "Approvals",
  providers: "AI providers",
  integrations: "Integrations",
  monitoring: "Monitoring",
};

type Props = {
  route: Route;
  runs: readonly Run[];
  isNavOpen: boolean;
  onOpenNav: () => void;
};

/** App header: where you are, what needs you, and the theme. */
export function Topbar({ route, runs, isNavOpen, onOpenNav }: Props) {
  const current = route.name === "run" ? runs.find((r) => r.id === route.runId) : undefined;
  const running = runs.filter((r) => r.status === "running").length;
  const waiting = runs.filter((r) => r.status === "awaiting_approval");
  const place = current ? firstLine(current.task) : SECTION[route.name];

  // Name the browser tab after the page, for tab switching and screen readers.
  useEffect(() => {
    document.title = `${place} · AgentForge`;
  }, [place]);

  return (
    <header className="topbar">
      <button
        type="button"
        className="icon-btn topbar__menu"
        aria-label="Open navigation"
        aria-expanded={isNavOpen}
        aria-controls="sidebar"
        onClick={onOpenNav}
      >
        <Menu size={20} aria-hidden />
      </button>
      <span className="topbar__brand">
        <BrandMark />
      </span>
      <nav className="topbar__crumbs" aria-label="Breadcrumb">
        <span className="topbar__section">{SECTION[route.name]}</span>
        {current && (
          <>
            <span className="topbar__sep" aria-hidden>
              /
            </span>
            <span className="topbar__current" aria-current="page">
              {firstLine(current.task)}
            </span>
          </>
        )}
      </nav>
      <div className="topbar__status" aria-live="polite">
        {waiting.length > 0 && (
          <a className="status-pill status-pill--gate" href={routeHref.approvals}>
            <ShieldAlert size={14} aria-hidden />
            {waiting.length === 1 ? "1 task needs approval" : `${waiting.length} tasks need approval`}
          </a>
        )}
        {running > 0 && (
          <span className="status-pill">
            <span className="status-dot" data-status="running" aria-hidden />
            {running} running
          </span>
        )}
      </div>
      <ThemeSwitch />
    </header>
  );
}
