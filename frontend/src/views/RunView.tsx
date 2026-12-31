import { useEffect, useMemo, useRef, useState } from "react";
import { confirmAction } from "../lib/confirm";
import {
  AlertCircle,
  Bot,
  Coins,
  Folder,
  Link2,
  Loader2,
  Paperclip,
  Pause,
  Play,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Square,
  Users,
  WifiOff,
} from "lucide-react";
import { api, errorMessage } from "../api/client";
import { CopyButton } from "../components/ui/CopyButton";
import { ACTIVE_STATUSES, type Provider, type Run } from "../api/types";
import { PlanPanel } from "../components/PlanPanel";
import { RunIssues } from "../components/RunIssues";
import { AgentCards } from "../components/AgentCards";
import { ContinueBox } from "../components/ContinueBox";
import { Timeline } from "../components/Timeline";
import { navigate, routeHref } from "../hooks/useHashRoute";
import { saveDraft } from "../lib/draft";
import { agentStates } from "../lib/agents";
import { pauseReason } from "../lib/pause";
import { toast } from "../lib/toast";
import { ContinueDrawer } from "../components/ContinueDrawer";
import { permissionSummary } from "../components/PermissionsPicker";
import { buildPlan } from "../lib/plan";
import { useRunEvents } from "../hooks/useRunEvents";
import { LoadError, LoadingState } from "../components/States";
import { firstLine, formatTokens, modelLabel, runState } from "../lib/format";
import { buildTimeline, findPendingApproval, latestUsage } from "../lib/timeline";

/** Above this many characters (or four lines) the task is folded. */
const LONG_TASK = 280;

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
  const [isContinuing, setContinuing] = useState(false);
  const [isPausing, setPausing] = useState(false);
  const activity = useRef<HTMLDivElement>(null);
  const focusActivity = useRef(false);
  // Bumped to read the task again after a failed load.
  const [attempt, setAttempt] = useState(0);
  // Bumped after a resume, to follow the run's live events again.
  const [stream, setStream] = useState(0);
  const [isTaskOpen, setTaskOpen] = useState(false);
  const { events, state } = useRunEvents(runId, stream);
  const entries = useMemo(() => buildTimeline(events), [events]);
  const plan = useMemo(() => buildPlan(events), [events]);
  const lastEvent = events.at(-1);

  // Refresh the run record whenever a new event arrives; events carry status changes.
  useEffect(() => {
    let isCurrent = true;
    api
      .getRun(runId)
      .then((next) => {
        if (!isCurrent) return;
        setRun((current) => current && current.id === next.id &&
          Date.parse(current.updated_at) > Date.parse(next.updated_at) ? current : next);
        setLoadError(null);
      })
      .catch((err: unknown) => isCurrent && setLoadError(errorMessage(err)));
    return () => {
      isCurrent = false;
    };
  }, [runId, lastEvent?.seq, attempt, stream]);

  // An ended SSE stream cannot announce a retry from the inbox, another tab or the server.
  const listed = runs.find((item) => item.id === runId);
  useEffect(() => {
    if (!run || !listed || ACTIVE_STATUSES.has(run.status)) return;
    if (!(Date.parse(listed.updated_at) > Date.parse(run.updated_at))) return;
    setRun(listed);
    setContinuing(false);
    setStream((n) => n + 1);
  }, [listed, run]);

  useEffect(() => {
    if (run?.status !== "running") setPausing(false);
    if (focusActivity.current && activity.current) {
      focusActivity.current = false;
      activity.current.focus({ preventScroll: true });
      activity.current.scrollIntoView?.({ block: "nearest" });
    }
  }, [run, stream]);

  const status = run?.status;
  useEffect(() => {
    if (status) onStatusChange();
  }, [status, onStatusChange]);

  if (loadError && !run) {
    return (
      <div className="page">
        <LoadError message={loadError} onRetry={() => setAttempt((n) => n + 1)} />
      </div>
    );
  }
  if (!run) {
    return (
      <div className="page">
        <LoadingState label="Loading the task…" />
      </div>
    );
  }

  const provider = providers.find((p) => p.id === run.provider_id);
  const isActive = ACTIVE_STATUSES.has(run.status);
  const canContinue = !isActive && run.status !== "completed" && run.resumable;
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

  const isLongTask = run.task.length > LONG_TASK || run.task.split("\n").length > 4;

  const showRequest = () => {
    const gate = document.querySelector<HTMLElement>(".timeline .gate");
    gate?.scrollIntoView({ block: "center" });
    // Focus the request itself, never one of its buttons: a stray Enter must not decide.
    gate?.focus({ preventScroll: true });
  };

  const cancel = async () => {
    const confirmed = await confirmAction({
      message: "Stop this task? Changes already made stay.",
      confirmLabel: "Stop task",
      tone: "danger",
    });
    if (!confirmed) return;
    setCancelling(true);
    setActionError(null);
    try {
      setRun(await api.cancelRun(run.id));
      setContinuing(false);
      setStream((n) => n + 1);
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      setCancelling(false);
    }
  };

  const pause = async () => {
    if (isPausing) return;
    setPausing(true);
    setActionError(null);
    try {
      await api.pauseRun(run.id);
      toast("Pausing after the current step");
    } catch (err) {
      setPausing(false);
      setActionError(errorMessage(err));
    }
  };

  const continued = (next: Run) => {
    setContinuing(false);
    setActionError(null);
    if (next.id !== runId) {
      navigate(routeHref.run(next.id));
      return;
    }
    focusActivity.current = true;
    setRun(next);
    setStream((n) => n + 1);
  };

  return (
    <div className="page page--run">
      <header className="run-head">
        <div className="run-head__top">
          <h1 dir="auto"
            className="run-head__task"
            id="run-task"
            data-clamped={isLongTask && !isTaskOpen}
          >
            {run.task}
          </h1>
          <div className="run-head__actions">
          {run.status === "running" && (
            <button type="button" className="btn" disabled={isPausing || isCancelling} onClick={() => void pause()}>
              <Pause size={14} aria-hidden /> {isPausing ? "Pausing…" : "Pause"}
            </button>
          )}
          {(isActive || run.paused) && (
            <button type="button" className="btn" onClick={cancel} disabled={isCancelling}>
              <Square size={14} aria-hidden /> {isCancelling ? "Stopping…" : "Stop"}
            </button>
          )}
          {canContinue ? (
            <button
              type="button"
              className="btn btn--primary"
              onClick={() => setContinuing(true)}
              disabled={isCancelling}
              aria-describedby="resume-note"
            >
              <Play size={14} aria-hidden /> Continue
            </button>
          ) : !isActive && (
            <button type="button" className="btn" onClick={runAgain}>
              <RotateCcw size={14} aria-hidden /> Run again
            </button>
          )}
          </div>
        </div>
        {isLongTask && (
          <button
            type="button"
            className="btn btn--ghost run-head__more"
            aria-expanded={isTaskOpen}
            aria-controls="run-task"
            onClick={() => setTaskOpen((open) => !open)}
          >
            {isTaskOpen ? "Show less" : "Show the whole task"}
          </button>
        )}
        {actionError && (
          <div className="notice notice--error" role="alert">
            <AlertCircle size={16} aria-hidden /> {actionError}
          </div>
        )}
      </header>
      <RunIssues runId={run.id} parentId={run.parent_run_id ?? null} isDone={run.status === "completed"} />

      <div className="run-layout">
      <aside className="run-layout__aside" aria-label="Task details">
      <section className="run-details" aria-labelledby="run-details-title">
        <h2 className="run-details__title" id="run-details-title">
          Details
        </h2>
        <div className="run-head__meta">
          <StatusBadge run={run} />
          {run.mode === "team" && (
            <span>
              <Users size={14} aria-hidden /> Team
            </span>
          )}
          <span className="copy-row">
            <Folder size={14} aria-hidden />
            <span className="mono">{run.workspace}</span>
            <CopyButton text={run.workspace} what="folder path" />
          </span>
          {provider && (
            <span>
              <Bot size={14} aria-hidden />
              <span dir="auto">{modelLabel(provider.name, provider.model)}</span>
            </span>
          )}
          {usage.input + usage.output > 0 && (
            <span title={`${usage.input} input + ${usage.output} output tokens`}>
              <Coins size={14} aria-hidden /> {formatTokens(usage.input)} in ·{" "}
              {formatTokens(usage.output)} out tokens
            </span>
          )}
          <span className="copy-row">
            <span className="mono">{run.id}</span>
            <CopyButton text={run.id} what="task ID" />
          </span>
          {state === "reconnecting" && (
            <span role="status">
              <WifiOff size={14} aria-hidden /> Reconnecting…
            </span>
          )}
        </div>

      {run.context_run_ids.length > 0 && (
        <p className="context-chips">
          <Link2 size={14} aria-hidden />
          {run.parent_run_id ? "Continues" : "Context from"}
          {run.context_run_ids.map((id) => (
            <a dir="auto" key={id} className="chip" href={routeHref.run(id)}>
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

      {isCustomized(run.permissions) && (
        <p className="context-chips">
          <ShieldCheck size={14} aria-hidden /> Approvals
          <span dir="auto" className="tag">{permissionSummary(run.permissions)}</span>
        </p>
      )}

      </section>
      {plan && <PlanPanel plan={plan} />}
      </aside>

      <div className="run-layout__main">
      <AgentCards agents={agents} workflowName={run.workflow_name} edges={run.edges} />

      <Timeline entries={entries} />

      <div ref={activity} tabIndex={-1} role="region" aria-label="Current task step">
      {canContinue && (
        <section className="panel stack" aria-labelledby="resume-title">
          <h2 dir="auto" className="panel__title" id="resume-title">
            {run.paused ? pauseReason(run.paused) : "Task stopped"}
          </h2>
          <p id="resume-note">
            {run.suggestion && `${run.suggestion} `}
            Continue from the last saved step in this workspace. Finished steps are kept.
          </p>
          <div className="run-head__actions">
            <button type="button" className="btn btn--primary" disabled={isCancelling}
              onClick={() => setContinuing(true)} aria-describedby="resume-note">
              <Play size={14} aria-hidden /> Continue from here
            </button>
          </div>
        </section>
      )}
      {isActive && !pending && (
        <p className="working" role="status">
          <Loader2 size={16} className="spin" aria-hidden /> Agent is working…
        </p>
      )}
      {isActive && pending && (
        <p className="notice load-error" role="status">
          <ShieldCheck size={16} aria-hidden />
          <span className="load-error__message">Waiting for your approval.</span>
          <button type="button" className="btn load-error__retry" onClick={showRequest}>
            Show the request
          </button>
        </p>
      )}
      </div>
      {!isActive && !canContinue && <ContinueBox run={run} onStarted={onStatusChange} />}
      {canContinue && (
        <details>
          <summary>Start a separate follow-up instead</summary>
          <ContinueBox run={run} onStarted={onStatusChange} />
        </details>
      )}
      </div>
      </div>
      {isContinuing && (
        <ContinueDrawer run={run} onClose={() => setContinuing(false)} onContinued={continued} />
      )}
    </div>
  );
}

function StatusBadge({ run }: { run: Run }) {
  const { tone, label } = runState(run);
  return (
    <span className="badge" data-status={tone}>
      <span className="status-dot" data-status={tone} aria-hidden />
      {label}
    </span>
  );
}

function isCustomized(permissions: Run["permissions"] | undefined): boolean {
  return Boolean(permissions && Object.values(permissions).some((mode) => mode !== "ask"));
}
