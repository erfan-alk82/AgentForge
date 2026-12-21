import { useEffect, useState } from "react";
import { api, NETWORK_ERROR_MESSAGE, setAuthToken, loadAuthToken } from "./api/client";
import { ACTIVE_STATUSES } from "./api/types";
import { ConfirmHost } from "./components/ConfirmHost";
import { Sidebar } from "./components/Sidebar";
import { ConnectionBanner } from "./components/States";
import { ToastHost } from "./components/ToastHost";
import { Topbar } from "./components/Topbar";
import { useHashRoute } from "./hooks/useHashRoute";
import { useResource } from "./hooks/useResource";
import { NewTaskView } from "./views/NewTaskView";
import { ApprovalsView } from "./views/ApprovalsView";
import { ProvidersView } from "./views/ProvidersView";
import { RunView } from "./views/RunView";
import { WorkspacesView } from "./views/WorkspacesView";
import { AgentsView } from "./views/AgentsView";
import { IntegrationsView } from "./views/IntegrationsView";
import { MonitoringView } from "./views/MonitoringView";
import { SkillsView } from "./views/SkillsView";
import { MemoryView } from "./views/MemoryView";
import { SettingsView } from "./views/SettingsView";
import { ChatView } from "./views/ChatView";
import { SignInView } from "./views/SignInView";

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
  const [authReady, setAuthReady] = useState(false);
  const [authMode, setAuthMode] = useState<string | null>(null);

  useEffect(() => {
    try {
      localStorage.setItem(NAV_KEY, isNavCollapsed ? "collapsed" : "expanded");
    } catch {
      // Optional convenience; ignore unavailable storage.
    }
  }, [isNavCollapsed]);

  // Resolve authentication before rendering the app shell.
  useEffect(() => {
    async function initialize() {
      const restored = loadAuthToken();
      if (restored) {
        setAuthReady(true);
        return;
      }
      try {
        const result = await api.auth.status();
        setAuthMode(result.mode);
        if (!result.token_required) {
          setAuthReady(true);
          return;
        }
        if (result.mode === "local") {
          const logged = await api.auth.login();
          if (logged.token) {
            setAuthToken(logged.token);
          }
        }
        setAuthReady(true);
      } catch {
        setAuthReady(true);
      }
    }

    initialize();
  }, []);

  if (!authReady) return null;

  const requiresSignIn = authMode !== null && !loadAuthToken();
  if (requiresSignIn && route.name !== "signin") {
    return <SignInView />;
  }

  const providers = useResource(api.listProviders);
  const status = useResource(api.status);
  const workspaces = useResource(api.listWorkspaces);
  const [hasActiveRun, setHasActiveRun] = useState(false);
  const runs = useResource(api.listRuns, hasActiveRun ? RUNS_POLL_ACTIVE_MS : RUNS_POLL_IDLE_MS);

  const runList = runs.data;
  useEffect(() => {
    setHasActiveRun(Boolean(runList?.some((run) => ACTIVE_STATUSES.has(run.status))));
  }, [runList]);

  // Close the mobile drawer whenever the route changes.
  useEffect(() => setNavOpen(false), [route]);

  return (
    <div className="shell" data-nav={isNavCollapsed ? "collapsed" : "expanded"}>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      {isNavOpen && (
        <div className="backdrop" aria-hidden onClick={() => setNavOpen(false)} />
      )}
      <Sidebar
        route={route}
        runs={runs}
        isOpen={isNavOpen}
        isCollapsed={isNavCollapsed}
        onToggleCollapsed={() => setNavCollapsed((value) => !value)}
        onClose={() => setNavOpen(false)}
      />
      <div className="shell__content">
        <Topbar
          route={route}
          runs={runList ?? []}
          isNavOpen={isNavOpen}
          onOpenNav={() => setNavOpen(true)}
        />
        {runs.error === NETWORK_ERROR_MESSAGE && <ConnectionBanner onRetry={runs.reload} />}
        <main id="main" className="main" tabIndex={-1}>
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
        {route.name === "integrations" && <IntegrationsView />}
        {route.name === "skills" && <SkillsView />}
        {route.name === "memory" && <MemoryView workspaces={workspaces} />}
        {route.name === "settings" && <SettingsView />}
        {route.name === "approvals" && <ApprovalsView />}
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
        </main>
      </div>
      <ConfirmHost />
      <ToastHost />
    </div>
  );
}
