import { useState } from "react";
import { api, errorMessage } from "../api/client";
import type { DeployConfig, Deployment, Project } from "../api/types";
import { useResource } from "../hooks/useResource";
import { confirmAction } from "../lib/confirm";
import { LoadError, LoadingState } from "./States";
import { SaveRow, type SaveStatus } from "./ui/SaveRow";

/** What happens after a merge, and what was deployed. Shown to the project's owner. */
export function DeploymentPanel({ project }: { project: Project }) {
  const config = useResource(() => api.deployConfig(project.id));
  const records = useResource(() => api.deployments(project.id), 5000);
  const reload = async () => {
    await Promise.all([config.reload(), records.reload()]);
  };

  return (
    <section className="split" aria-labelledby="deploy-title">
      <div className="split__intro">
        <h3 className="panel__title" id="deploy-title">
          Deploy
        </h3>
        <p className="field__hint">
          Runs after a pull request is merged, on the AgentForge server, without a sandbox. The
          commit is in AGENTFORGE_DEPLOY_SHA.
        </p>
      </div>
      <div className="split__body stack">
        {config.error ? (
          <LoadError message={config.error} onRetry={reload} />
        ) : !config.data ? (
          <LoadingState label="Loading deploy settings" />
        ) : (
          <DeployForm project={project} stored={config.data} onSaved={reload} />
        )}
        {records.error ? (
          <LoadError message={records.error} onRetry={reload} />
        ) : !records.data ? (
          <LoadingState label="Loading deployments" />
        ) : (
          <DeployHistory project={project} records={records.data} onChanged={reload} />
        )}
      </div>
    </section>
  );
}

function DeployForm({
  project,
  stored,
  onSaved,
}: {
  project: Project;
  stored: DeployConfig;
  onSaved: () => unknown;
}) {
  const [deploy, setDeploy] = useState(stored.deploy_command);
  const [rollback, setRollback] = useState(stored.rollback_command);
  const [webhook, setWebhook] = useState("");
  const [removeWebhook, setRemoveWebhook] = useState(false);
  const [auto, setAuto] = useState(stored.auto);
  const [status, setStatus] = useState<SaveStatus>("idle");
  const [error, setError] = useState<string | null>(null);
  const isDirty =
    deploy !== stored.deploy_command ||
    rollback !== stored.rollback_command ||
    auto !== stored.auto ||
    webhook !== "" ||
    removeWebhook;
  const edit =
    <T,>(set: (value: T) => void) =>
    (value: T) => {
      set(value);
      setStatus("idle");
    };

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setStatus("saving");
    try {
      await api.setDeployConfig(project.id, {
        deploy_command: deploy,
        rollback_command: rollback,
        auto,
        ...(removeWebhook ? { webhook: "" } : webhook ? { webhook } : {}),
      });
      setWebhook("");
      setRemoveWebhook(false);
      setStatus("saved");
      await onSaved();
    } catch (err) {
      setStatus("idle");
      setError(errorMessage(err));
    }
  };

  return (
    <form className="panel stack" onSubmit={(event) => void save(event)}>
      <label className="field">
        <span className="field__label">Deploy command</span>
        <input
          className="input mono"
          value={deploy}
          maxLength={2000}
          spellCheck={false}
          autoCapitalize="off"
          onChange={(event) => edit(setDeploy)(event.target.value)}
        />
      </label>
      <label className="field">
        <span className="field__label">Rollback command</span>
        <input
          className="input mono"
          value={rollback}
          maxLength={2000}
          spellCheck={false}
          autoCapitalize="off"
          onChange={(event) => edit(setRollback)(event.target.value)}
        />
      </label>
      <label className="field">
        <span className="field__label">Webhook</span>
        <input
          className="input mono"
          type="password"
          value={webhook}
          maxLength={1000}
          autoComplete="off"
          placeholder={stored.has_webhook ? "Saved. Type to replace it" : "https://"}
          onChange={(event) => edit(setWebhook)(event.target.value)}
        />
      </label>
      {stored.has_webhook && (
        <label>
          <input
            type="checkbox"
            checked={removeWebhook}
            onChange={(event) => edit(setRemoveWebhook)(event.target.checked)}
          />{" "}
          Remove the saved webhook
        </label>
      )}
      <label>
        <input
          type="checkbox"
          checked={auto}
          onChange={(event) => edit(setAuto)(event.target.checked)}
        />{" "}
        Deploy after a merge without asking
      </label>
      {error && (
        <p dir="auto" className="field__error" role="alert">
          {error}
        </p>
      )}
      <SaveRow status={status} isDirty={isDirty} label="Save deploy" />
    </form>
  );
}

function describe(record: Deployment) {
  const what = record.command || "the webhook";
  return record.command && record.webhook ? `${what}, then the webhook` : what;
}

function DeployHistory({
  project,
  records,
  onChanged,
}: {
  project: Project;
  records: Deployment[];
  onChanged: () => unknown;
}) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const act = async (work: () => Promise<unknown>) => {
    setError(null);
    setBusy(true);
    try {
      await work();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
      await onChanged();
    }
  };

  const approve = async (record: Deployment) => {
    const confirmed = await confirmAction({
      message: `Run the ${record.kind} of ${record.sha.slice(0, 12) || "the previous state"}?`,
      details: <code className="mono">{describe(record)}</code>,
      confirmLabel: record.kind === "deploy" ? "Deploy" : "Roll back",
    });
    if (confirmed) await act(() => api.approveDeployment(project.id, record.id));
  };

  const rollBack = () =>
    act(async () => {
      const record = await api.requestRollback(project.id);
      await approve(record);
    });

  const canRollBack = records.some((r) => r.kind === "deploy" && r.status === "succeeded");

  return (
    <div className="panel stack">
      <h4 className="panel__title">History</h4>
      {records.length === 0 && (
        <p className="field__hint">Nothing yet. A merged pull request appears here.</p>
      )}
      <ul className="stack">
        {records.map((record) => (
          <li key={record.id}>
            <strong>{record.kind}</strong> {record.sha.slice(0, 12)} · {record.status}
            <div className="field__hint">
              {record.requested_by}
              {record.approved_by && ` · approved by ${record.approved_by}`} ·{" "}
              {new Date(record.created_at).toLocaleString()}
            </div>
            {record.output && <pre className="mono">{record.output}</pre>}
            {record.status === "pending" && (
              <div className="form-actions">
                <button
                  type="button"
                  className="btn btn--primary"
                  disabled={busy}
                  onClick={() => void approve(record)}
                >
                  Review and run
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={busy}
                  onClick={() => void act(() => api.rejectDeployment(project.id, record.id))}
                >
                  Reject
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {error && (
        <p dir="auto" className="field__error" role="alert">
          {error}
        </p>
      )}
      <div className="form-actions">
        <button type="button" className="btn" disabled={busy || !canRollBack} onClick={rollBack}>
          Roll back last deploy
        </button>
        <button type="button" className="btn" onClick={() => void onChanged()}>
          Refresh
        </button>
      </div>
    </div>
  );
}
