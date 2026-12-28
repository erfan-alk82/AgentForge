import { useEffect } from "react";
import { Menu, ShieldAlert } from "lucide-react";
import type { Run } from "../api/types";
import { routeHref, type Route } from "../hooks/useHashRoute";
import { firstLine } from "../lib/format";
import { groupLabel, pageLabel } from "../lib/nav";
import { BrandMark } from "./BrandMark";
import { QuickSwitcher } from "./QuickSwitcher";
import { ThemeSwitch } from "./ThemeSwitch";

type Props = {
  route: Route;
  runs: readonly Run[];
  isNavOpen: boolean;
  onOpenNav: () => void;
};

/** App header: where you are on the left, search in reach, status and theme on the right. */
export function Topbar({ route, runs, isNavOpen, onOpenNav }: Props) {
  const current = route.name === "run" ? runs.find((r) => r.id === route.runId) : undefined;
  const running = runs.filter((r) => r.status === "running").length;
  const waiting = runs.filter((r) => r.status === "awaiting_approval");
  const section = pageLabel(route.name);
  const group = groupLabel(route.name);
  const place = current ? firstLine(current.task) : section;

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
        {group && (
          <>
            <span className="topbar__group">{group}</span>
            <span className="topbar__sep" aria-hidden>
              /
            </span>
          </>
        )}
        <span className="topbar__section" aria-current={current ? undefined : "page"}>
          {section}
        </span>
        {current && (
          <>
            <span className="topbar__sep" aria-hidden>
              /
            </span>
            <span className="topbar__current" aria-current="page">
              {place}
            </span>
          </>
        )}
      </nav>
      <QuickSwitcher runs={runs} />
      <div className="topbar__status" aria-live="polite">
        {waiting.length > 0 && (
          <a className="status-pill status-pill--gate" href={routeHref.approvals}>
            <ShieldAlert size={14} aria-hidden />
            <span>
              {waiting.length}{" "}
              <span className="status-pill__text">
                {waiting.length === 1 ? "task needs approval" : "tasks need approval"}
              </span>
            </span>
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
