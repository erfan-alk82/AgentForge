import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  Bot,
  Coins,
  Folder,
  GitFork,
  Link2,
  Loader2,
  Paperclip,
  RotateCcw,
  Sparkles,
  Square,
  Users,
  WifiOff,
} from "lucide-react";
import { api, errorMessage } from "../api/client";
import { ACTIVE_STATUSES, type Provider, type Run, type RunStatus } from "../api/types";
import { PlanPanel } from "../components/PlanPanel";
import { AgentCards } from "../components/AgentCards";
import { ContinueBox } from "../components/ContinueBox";
import { Timeline } from "../components/Timeline";
import { navigate, routeHref } from "../hooks/useHashRoute";
import { saveDraft } from "../lib/draft";
import { agentKey, agentStates, type AgentState } from "../lib/agents";
import type { NodeActivity } from "../components/flow/FlowParts";
import { useResource } from "../hooks/useResource";
import { buildPlan } from "../lib/plan";
import { useRunEvents } from "../hooks/useRunEvents";
import { firstLine, formatTokens, STATUS_LABEL } from "../lib/format";
import { buildTimeline, findPendingApproval, latestUsage } from "../lib/timeline";

type Props = {
  runId: string;
  providers: readonly Provider[];
  onStatusChange: () => void;
  runs: readonly Run[];
};

export function RunView({ runId, providers, onStatusChange, runs }: Props) {
  const [run, setRun] = useState<Run | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [isCancelling, setCancelling] = useState(false);
  const { events, state } = useRunEvents(runId);
  const entries = useMemo(() => buildTimeline(events), [events]);
  const plan = useMemo(() => buildPlan(events), [events]);
  const lastEvent = events.at(-1);

  // Refresh the run record whenever a new event arrives; events carry status changes.
  useEffect(() => {
    let isCurrent = true;
    api
      .getRun(runId)
      .then((next) => isCurrent && setRun(next))
      .catch((err: unknown) => isCurrent && setLoadError(errorMessage(err)));
    return () => {
      isCurrent = false;
    };
  }, [runId, lastEvent?.seq]);

  const status = run?.status;
  useEffect(() => {
    if (status) onStatusChange();
  }, [status, onStatusChange]);

  if (loadError && !run) {
    return (
      <div className="page">
        <div className="notice notice--error" role="alert">
          <AlertCircle size={16} aria-hidden /> {loadError}
        </div>
      </div>
    );
  }
  if (!run) {
    return (
      <div className="page" aria-busy="true">
        <div className="skeleton" style={{ width: "60%", height: 22 }} />
        <div className="skeleton" style={{ marginTop: 16, width: "35%" }} />
      </div>
    );
  }

  const provider = providers.find((p) => p.id === run.provider_id);
  const isActive = ACTIVE_STATUSES.has(run.status);
  const pending = findPendingApproval(entries);
  // Live totals while running; the stored totals cover runs loaded after they finished.
  const usage = latestUsage(events) ?? { input: run.input_tokens, output: run.output_tokens };
  const agents = agentStates(run.agents, events, isActive);
  const taskOf = (id: string) => runs.find((r) => r.id === id)?.task ?? "Earlier task";

  const runAgain = () => {
    saveDraft({
      task: run.task,
      mode: run.mode,
      providerId: run.provider_id,
      workspacePath: run.workspace,
    });
    navigate(routeHref.newTask);
  };

  const cancel = async () => {
    setCancelling(true);
    setActionError(null);
    try {
      setRun(await api.cancelRun(run.id));
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      setCancelling(false);
    }
  };

  return (
    <div className="page">
      <header className="run-head">
        <div className="run-head__top">
          <h1 className="run-head__task">{run.task}</h1>
          {isActive ? (
            <button type="button" className="btn" onClick={cancel} disabled={isCancelling}>
              <Square size={14} aria-hidden /> {isCancelling ? "Stopping…" : "Stop"}
            </button>
          ) : (
            <button type="button" className="btn" onClick={runAgain}>
              <RotateCcw size={14} aria-hidden /> Run again
            </button>
          )}
        </div>
        <div className="run-head__meta">
          <StatusBadge status={run.status} />
          {run.mode === "team" && (
            <span>
              <Users size={14} aria-hidden /> Team
            </span>
          )}
          <span>
            <Folder size={14} aria-hidden /> <span className="mono">{run.workspace}</span>
          </span>
          {provider && (
            <span>
              <Bot size={14} aria-hidden /> {provider.name} · {provider.model}
            </span>
          )}
          {usage.input + usage.output > 0 && (
            <span title={`${usage.input} input + ${usage.output} output tokens`}>
              <Coins size={14} aria-hidden /> {formatTokens(usage.input)} in ·{" "}
              {formatTokens(usage.output)} out tokens
            </span>
          )}
          {state === "reconnecting" && (
            <span role="status">
              <WifiOff size={14} aria-hidden /> Reconnecting…
            </span>
          )}
        </div>
        {actionError && (
          <div className="notice notice--error" role="alert">
            <AlertCircle size={16} aria-hidden /> {actionError}
          </div>
        )}
      </header>

      {run.context_run_ids.length > 0 && (
        <p className="context-chips">
          <Link2 size={14} aria-hidden />
          {run.parent_run_id ? "Continues" : "Context from"}
          {run.context_run_ids.map((id) => (
            <a key={id} className="chip" href={routeHref.run(id)}>
              {firstLine(taskOf(id))}
            </a>
          ))}
        </p>
      )}

      {run.skills.length > 0 && (
        <p className="context-chips">
          <Sparkles size={14} aria-hidden /> Skills
          {run.skills.map((skill) => (
            <span key={skill} className="tag tag--accent">
              {skill}
            </span>
          ))}
        </p>
      )}

      {run.files.length > 0 && (
        <p className="context-chips">
          <Paperclip size={14} aria-hidden /> Files
          {run.files.map((file) => (
            <span key={file} className="tag mono">
              {file}
            </span>
          ))}
        </p>
      )}

      <AgentCards agents={agents} workflowName={run.workflow_name} />

      {run.mode === "team" && run.workflow_id && (
        <RunWorkflow workflowId={run.workflow_id} providers={providers} agents={agents} />
      )}

      {plan && <PlanPanel plan={plan} />}

      <Timeline entries={entries} />

      {isActive && !pending && (
        <p className="working" role="status">
          <Loader2 size={16} className="spin" aria-hidden /> Agent is working…
        </p>
      )}
      {!isActive && <ContinueBox run={run} onStarted={onStatusChange} />}
    </div>
  );
}

function StatusBadge({ status }: { status: RunStatus }) {
  return (
    <span className="badge" data-status={status}>
      <span className="status-dot" data-status={status} aria-hidden />
      {STATUS_LABEL[status]}
    </span>
  );
}

const WorkflowGraph = lazy(() =>
  import("../components/flow/WorkflowGraph").then((m) => ({ default: m.WorkflowGraph })),
);

/** The run's workflow as a live graph: which step is waiting, working or done. */
function RunWorkflow({
  workflowId,
  providers,
  agents,
}: {
  workflowId: string;
  providers: readonly Provider[];
  agents: readonly AgentState[];
}) {
  const workflows = useResource(api.listWorkflows);
  const agentList = useResource(api.listAgents);
  const workflow = workflows.data?.find((w) => w.id === workflowId);
  if (!workflow || !agentList.data) return null;
  const activity: Record<string, NodeActivity> = Object.fromEntries(
    agents.map((a) => [agentKey(a), a.activity]),
  );
  return (
    <details className="run-flow" open>
      <summary className="run-flow__summary">
        <GitFork size={14} aria-hidden /> How this workflow runs
      </summary>
      <Suspense fallback={<p className="working">Loading graph…</p>}>
        <WorkflowGraph
          workflow={workflow}
          agents={agentList.data}
          providers={providers}
          activity={activity}
        />
      </Suspense>
    </details>
  );
}
