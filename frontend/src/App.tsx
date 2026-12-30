import { useCallback, useEffect, useState, useRef } from "react";
import { toast } from "./lib/toast";
import { api, NETWORK_ERROR_MESSAGE } from "./api/client";
import { ACTIVE_STATUSES } from "./api/types";
import { ConfirmHost } from "./components/ConfirmHost";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { Sidebar } from "./components/Sidebar";
import { ConnectionBanner } from "./components/States";
import { ToastHost } from "./components/ToastHost";
import { Topbar } from "./components/Topbar";
import { useHashRoute } from "./hooks/useHashRoute";
import { RepositoryPage } from "./components/RepositoryPage";
import { useProjectEvents } from "./hooks/useProjectEvents";
import { useResource } from "./hooks/useResource";
import { NewTaskView } from "./views/NewTaskView";
import { ApprovalsView } from "./views/ApprovalsView";
import { ProvidersView } from "./views/ProvidersView";
import { RunView } from "./views/RunView";
import { WorkspacesView } from "./views/WorkspacesView";
import { AgentsView } from "./views/AgentsView";
import { GitHubAppReturn } from "./components/GitHubAppReturn";
import { IntegrationsView } from "./views/IntegrationsView";
import { IssuesView } from "./views/IssuesView";
import { MonitoringView } from "./views/MonitoringView";
import { SkillsView } from "./views/SkillsView";
import { SpecsView } from "./views/SpecsView";
import { MemoryView } from "./views/MemoryView";
import { SettingsView } from "./views/SettingsView";
import { ChatView } from "./views/ChatView";

const RUNS_POLL_ACTIVE_MS = 2_000;
const RUNS_POLL_IDLE_MS = 10_000;
const NAV_KEY = "agentforge.nav";

function readNavCollapsed(): boolean {
  try {
    return localStorage.getItem(NAV_KEY) === "collapsed";
  } catch {
    return false;
  }
}

export function App() {
  const route = useHashRoute();
  const [isNavOpen, setNavOpen] = useState(false);
  const [isNavCollapsed, setNavCollapsed] = useState(readNavCollapsed);
  useEffect(() => {
    try {
      localStorage.setItem(NAV_KEY, isNavCollapsed ? "collapsed" : "expanded");
    } catch {
      // Optional convenience; ignore unavailable storage.
    }
  }, [isNavCollapsed]);
  const providers = useResource(api.listProviders);
  const status = useResource(api.status);
  const workspaces = useResource(api.listWorkspaces);
  const [hasActiveRun, setHasActiveRun] = useState(false);
  const runs = useResource(api.listRuns, hasActiveRun ? RUNS_POLL_ACTIVE_MS : RUNS_POLL_IDLE_MS);

  useProjectEvents(["run.", "approval."], runs.reload);

  const runList = runs.data;
  useEffect(() => {
    setHasActiveRun(Boolean(runList?.some((run) => ACTIVE_STATUSES.has(run.status))));
  }, [runList]);

  // Say when a task starts waiting; those already waiting at load are only listed.
  const seenPaused = useRef<Set<string> | null>(null);
  useEffect(() => {
    if (!runList) return;
    const paused = runList.filter((run) => run.paused);
    if (seenPaused.current) {
      for (const run of paused) {
        if (!seenPaused.current.has(run.id)) toast(`Task paused: ${run.task.slice(0, 60)}`);
      }
    }
    seenPaused.current = new Set(paused.map((run) => run.id));
  }, [runList]);

  const closeNav = useCallback(() => setNavOpen(false), []);

  // The drawer only exists on narrow screens; widening the window must not leave the page inert.
  useEffect(() => {
    const wide = window.matchMedia?.("(min-width: 861px)");
    wide?.addEventListener("change", closeNav);
    return () => wide?.removeEventListener("change", closeNav);
  }, [closeNav]);

  // Close the mobile drawer whenever the route changes.
  useEffect(() => setNavOpen(false), [route]);

  return (
    <div className="shell" data-nav={isNavCollapsed ? "collapsed" : "expanded"}>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      {isNavOpen && (
        <div className="backdrop" aria-hidden onClick={closeNav} />
      )}
      <Sidebar
        route={route}
        runs={runs}
        isOpen={isNavOpen}
        isCollapsed={isNavCollapsed}
        onToggleCollapsed={() => setNavCollapsed((value) => !value)}
        onClose={closeNav}
      />
      {/* Behind the open drawer the page can be neither clicked nor tabbed into. */}
      <div className="shell__content" inert={isNavOpen}>
        <Topbar
          route={route}
          runs={runList ?? []}
          isNavOpen={isNavOpen}
          onOpenNav={() => setNavOpen(true)}
        />
        {runs.error === NETWORK_ERROR_MESSAGE && <ConnectionBanner onRetry={runs.reload} />}
        <main id="main" className="main" tabIndex={-1}>
        <ErrorBoundary key={route.name === "run" ? route.runId : route.name}>
          {route.name === "providers" && (
            <ProvidersView
              providers={providers}
              inContainer={status.data?.in_container ?? false}
              litellmAvailable={status.data?.litellm_available ?? false}
              onChange={() => void status.reload()}
            />
          )}
          {route.name === "new" && (
            <NewTaskView
              providers={providers}
              workspaces={workspaces}
              runs={runList ?? []}
              onCreated={() => {
                void runs.reload();
                void workspaces.reload();
              }}
            />
          )}
          {route.name === "agents" && <AgentsView providers={providers} />}
          {route.name === "monitoring" && <MonitoringView />}
          {route.name === "integrations" &&
            (route.repo ? (
              <RepositoryPage key={route.repo} repo={route.repo} />
            ) : (
              <IntegrationsView />
            ))}
          {route.name === "skills" && <SkillsView />}
          {route.name === "memory" && <MemoryView workspaces={workspaces} />}
          {route.name === "settings" && <SettingsView />}
          {route.name === "approvals" && <ApprovalsView />}
          {route.name === "specs" && <SpecsView />}
          {route.name === "issues" && <IssuesView providers={providers.data ?? []} />}
          {route.name === "chat" && <ChatView chatId={route.chatId} providers={providers} />}
          {route.name === "workspaces" && (
            <WorkspacesView workspaces={workspaces} roots={status.data?.workspace_roots ?? []} />
          )}
          {route.name === "run" && (
            <RunView
              key={route.runId}
              runId={route.runId}
              providers={providers.data ?? []}
              onStatusChange={runs.reload}
              runs={runList ?? []}
            />
          )}
        </ErrorBoundary>
        </main>
      </div>
      <GitHubAppReturn />
      <ConfirmHost />
      <ToastHost />
    </div>
  );
}
