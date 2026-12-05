import { useEffect, useState } from "react";
import { Menu } from "lucide-react";
import { api } from "./api/client";
import { ACTIVE_STATUSES } from "./api/types";
import { BrandMark } from "./components/BrandMark";
import { Sidebar } from "./components/Sidebar";
import { useHashRoute } from "./hooks/useHashRoute";
import { useResource } from "./hooks/useResource";
import { NewTaskView } from "./views/NewTaskView";
import { ProvidersView } from "./views/ProvidersView";
import { RunView } from "./views/RunView";
import { WorkspacesView } from "./views/WorkspacesView";
import { AgentsView } from "./views/AgentsView";
import { IntegrationsView } from "./views/IntegrationsView";
import { MonitoringView } from "./views/MonitoringView";

const RUNS_POLL_ACTIVE_MS = 2_000;
const RUNS_POLL_IDLE_MS = 10_000;

export function App() {
  const route = useHashRoute();
  const [isNavOpen, setNavOpen] = useState(false);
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
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="topbar">
        <BrandMark />
        <button
          type="button"
          className="icon-btn"
          aria-label="Open navigation"
          aria-expanded={isNavOpen}
          aria-controls="sidebar"
          onClick={() => setNavOpen(true)}
        >
          <Menu size={20} aria-hidden />
        </button>
      </header>
      {isNavOpen && (
        <div className="backdrop" aria-hidden onClick={() => setNavOpen(false)} />
      )}
      <Sidebar
        route={route}
        runs={runs}
        isOpen={isNavOpen}
        onClose={() => setNavOpen(false)}
      />
      <main id="main" className="main" tabIndex={-1}>
        {route.name === "providers" && (
          <ProvidersView
            providers={providers}
            inContainer={status.data?.in_container ?? false}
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
  );
}
