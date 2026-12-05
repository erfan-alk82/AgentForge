import { useEffect, useMemo, useState } from "react";
import { AlertCircle, Bot, Coins, Folder, Loader2, Square, WifiOff } from "lucide-react";
import { api, errorMessage } from "../api/client";
import { ACTIVE_STATUSES, type Provider, type Run, type RunStatus } from "../api/types";
import { Timeline } from "../components/Timeline";
import { useRunEvents } from "../hooks/useRunEvents";
import { formatTokens, STATUS_LABEL } from "../lib/format";
import { buildTimeline, findPendingApproval, latestUsage } from "../lib/timeline";

type Props = {
  runId: string;
  providers: readonly Provider[];
  onStatusChange: () => void;
};

export function RunView({ runId, providers, onStatusChange }: Props) {
  const [run, setRun] = useState<Run | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [isCancelling, setCancelling] = useState(false);
  const { events, state } = useRunEvents(runId);
  const entries = useMemo(() => buildTimeline(events), [events]);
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
          {isActive && (
            <button type="button" className="btn" onClick={cancel} disabled={isCancelling}>
              <Square size={14} aria-hidden /> {isCancelling ? "Stopping…" : "Stop"}
            </button>
          )}
        </div>
        <div className="run-head__meta">
          <StatusBadge status={run.status} />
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

      <Timeline entries={entries} />

      {isActive && !pending && (
        <p className="working" role="status">
          <Loader2 size={16} className="spin" aria-hidden /> Agent is working…
        </p>
      )}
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
