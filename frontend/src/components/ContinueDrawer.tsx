import { useCallback, useId, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Circle, Play, RotateCw } from "lucide-react";
import { api, ApiError, errorMessage } from "../api/client";
import type { Continuation, ContinueOptions, Permissions, Run } from "../api/types";
import { useResource } from "../hooks/useResource";
import { modelLabel } from "../lib/format";
import { Drawer } from "./Drawer";
import { PermissionsPicker } from "./PermissionsPicker";
import { LoadError, LoadingState } from "./States";
import { NumberField, numberProblem } from "./ui/NumberField";
import { Select } from "./ui/Select";

const STATE = {
  finished: { Icon: CheckCircle2, text: "Finished, its result is kept" },
  stopped: { Icon: RotateCw, text: "Stopped, goes on from its last step" },
  pending: { Icon: Circle, text: "Not started yet" },
};
const STEP_RANGE = { min: 1, max: 200 };

type Props = { run: Run; onClose: () => void; onContinued: (run: Run) => void };

/** What continuing a stopped task keeps and repeats, and what you may change first. */
export function ContinueDrawer({ run, onClose, onContinued }: Props) {
  const id = useId();
  const loaded = useResource(useCallback(() => api.continuation(run.id), [run.id]));
  const [provider, setProvider] = useState("");
  const [scope, setScope] = useState<"all" | "failing">("all");
  const [steps, setSteps] = useState<number | null>(null);
  const [instruction, setInstruction] = useState("");
  const [permissions, setPermissions] = useState<Permissions>(run.permissions);
  const [accepted, setAccepted] = useState(false);
  const [needsAnswer, setNeedsAnswer] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isBusy, setBusy] = useState(false);
  const submitting = useRef(false);
  const preview = loaded.error ? undefined : loaded.data;

  const submit = async () => {
    if (!preview?.can_continue || submitting.current) return;
    if (preview.changed_count > 0 && !accepted) {
      setNeedsAnswer(true);
      document.getElementById(`${id}-accept`)?.focus();
      return;
    }
    // The field already says what is wrong with it.
    if (steps !== null && numberProblem(steps, STEP_RANGE)) return;
    submitting.current = true;
    setBusy(true);
    setError(null);
    const options: ContinueOptions = {
      scope,
      ...(provider ? { provider_id: provider } : {}),
      ...(steps !== null ? { max_steps: steps } : {}),
      ...(instruction.trim() ? { instruction: instruction.trim() } : {}),
      ...(JSON.stringify(permissions) !== JSON.stringify(run.permissions) ? { permissions } : {}),
      ...(accepted ? { accept_changes: true } : {}),
    };
    try {
      onContinued(await api.resumeRun(run.id, options));
    } catch (err) {
      setError(errorMessage(err));
      if (err instanceof ApiError && (err.status === 409 || err.status === 0)) {
        setAccepted(false);
        setNeedsAnswer(false);
        await loaded.reload();
      }
      submitting.current = false;
      setBusy(false);
    }
  };

  // Which agents a change is for is only a question once there is a change and a choice.
  const asksScope = (preview?.steps.length ?? 0) > 1 && (provider !== "" || steps !== null);

  return (
    <Drawer
      isOpen
      title="Continue the stopped task"
      description="Finished steps are kept. Actions with an unknown outcome may need your approval."
      onClose={() => { if (!submitting.current) onClose(); }}
      onSubmit={() => void submit()}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={isBusy}>
            {preview && !preview.can_continue ? "Close" : "Cancel"}
          </button>
          {preview?.can_continue !== false && (
            <button
              type="submit"
              className="btn btn--primary"
              disabled={!preview || isBusy}
              aria-busy={isBusy}
            >
              <Play size={14} aria-hidden /> {isBusy ? "Continuing…" : "Continue"}
            </button>
          )}
        </>
      }
    >
      {!preview && !loaded.error && (
        <LoadingState label="Checking what can continue…" rows={3} />
      )}
      {!preview && loaded.error && <LoadError message={loaded.error} onRetry={loaded.reload} />}
      {preview && !preview.can_continue && (
        <div className="notice" role="status">
          <AlertTriangle size={16} aria-hidden /> <span>{preview.why_not}</span>
        </div>
      )}
      {preview?.can_continue && (
        <>
          <WhatHappens preview={preview} />
          {preview.changed_count > 0 && (
            <fieldset className="form-section">
              <legend className="field__label">
                {preview.changed_count === 1
                  ? "1 file changed since the task stopped"
                  : `${preview.changed_count} files changed since the task stopped`}
              </legend>
              <ul className="path-list">
                {preview.changed_files.map((path) => (
                  <li dir="ltr" key={path}>{path}</li>
                ))}
              </ul>
              {preview.changed_count > preview.changed_files.length && (
                <p className="field__hint">
                  and {preview.changed_count - preview.changed_files.length} more
                </p>
              )}
              <label className="check">
                <input
                  id={`${id}-accept`}
                  type="checkbox"
                  checked={accepted}
                  aria-invalid={needsAnswer}
                  aria-describedby={needsAnswer ? `${id}-answer` : undefined}
                  onChange={(e) => {
                    setAccepted(e.target.checked);
                    setNeedsAnswer(false);
                  }}
                />
                <span className="check__label">Continue with the folder as it is now</span>
              </label>
              {needsAnswer && (
                <p className="field__error" id={`${id}-answer`} role="alert">
                  Check these files first, then tick this box.
                </p>
              )}
            </fieldset>
          )}
          {!preview.folder_checked && (
            <p className="field__hint">
              AgentForge can’t tell whether the folder changed since the task stopped.
            </p>
          )}
          <ModelChoice value={provider} onChange={setProvider} />
          <NumberField
            label="Step limit (optional)"
            value={steps}
            onChange={setSteps}
            {...STEP_RANGE}
            isOptional
          />
          {asksScope && (
            <div className="field">
              <span className="field__label">Use the changes above for</span>
              <Select
                aria-label="Use the changes above for"
                value={scope}
                options={[
                  { value: "all", label: "Every agent" },
                  { value: "failing", label: "Only the agent that stopped" },
                ]}
                onChange={(value) => setScope(value as "all" | "failing")}
              />
            </div>
          )}
          <div className="field">
            <label className="field__label" htmlFor={`${id}-instruction`}>
              Extra instruction (optional)
            </label>
            <textarea
              id={`${id}-instruction`}
              className="textarea textarea--short"
              rows={3}
              maxLength={4000}
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
            />
          </div>
          <PermissionsPicker value={permissions} onChange={setPermissions} isCompact />
        </>
      )}
      {error && preview?.can_continue && (
        <div dir="auto" className="notice notice--error" role="alert">
          {error}
        </div>
      )}
    </Drawer>
  );
}

function WhatHappens({ preview }: { preview: Continuation }) {
  return (
    <>
      {preview.next_retry_at && (
        <p className="field__hint" role="status">
          Automatic retry eligible from{" "}
          <time dateTime={preview.next_retry_at}>{new Date(preview.next_retry_at).toLocaleString()}</time>.
          You can also continue manually.
        </p>
      )}
      {(preview.error || preview.suggestion) && (
        <div className="notice">
          <AlertTriangle size={16} aria-hidden />
          <span className="stopped-why">
            {preview.error && <span dir="auto">{preview.error}</span>}
            {preview.suggestion && <strong>{preview.suggestion}</strong>}
          </span>
        </div>
      )}
      <ul className="step-states" aria-label="What happens to each agent">
        {preview.steps.map((step) => {
          const { Icon, text } = STATE[step.state];
          return (
            <li key={step.node} data-state={step.state}>
              <Icon size={16} aria-hidden />
              <strong dir="auto">{step.name}</strong>
              <span dir="auto" className="field__hint">{text}</span>
            </li>
          );
        })}
      </ul>
    </>
  );
}

function ModelChoice({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const providers = useResource(api.listProviders);
  return (
    <div className="field">
      <span className="field__label">Model</span>
      <Select
        aria-label="Model"
        value={value}
        options={[
          { value: "", label: "The same as before" },
          ...(providers.data ?? []).map((p) => ({
            value: p.id,
            label: modelLabel(p.name, p.model),
          })),
        ]}
        onChange={onChange}
      />
      {providers.error && !providers.data && (
        <LoadError
          message={`Couldn’t load your other models. ${providers.error}`}
          onRetry={providers.reload}
        />
      )}
    </div>
  );
}
