import { useEffect, useState } from "react";
import { CheckCircle2, Circle, Play, XCircle } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Continuation, ContinueOptions, Permissions, Provider, Run } from "../api/types";
import { Drawer } from "./Drawer";
import { PermissionsPicker } from "./PermissionsPicker";
import { LoadingState } from "./States";
import { Select } from "./ui/Select";

const STATE = {
  finished: { Icon: CheckCircle2, text: "kept" },
  stopped: { Icon: XCircle, text: "stopped here, goes on from its last step" },
  pending: { Icon: Circle, text: "still to do" },
};

/** What continuing a stopped task keeps and repeats, and what you may change first. */
export function ContinueDrawer({
  run,
  onClose,
  onContinued,
}: {
  run: Run;
  onClose: () => void;
  onContinued: (run: Run) => void;
}) {
  const [preview, setPreview] = useState<Continuation | null>(null);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [provider, setProvider] = useState("");
  const [scope, setScope] = useState<"all" | "failing">("all");
  const [steps, setSteps] = useState("");
  const [instruction, setInstruction] = useState("");
  const [permissions, setPermissions] = useState<Permissions>(run.permissions);
  const [accepted, setAccepted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isBusy, setBusy] = useState(false);

  useEffect(() => {
    api.continuation(run.id).then(setPreview, (err) => setError(errorMessage(err)));
    api.listProviders().then(setProviders, () => setProviders([]));
  }, [run.id]);

  const needsAnswer = (preview?.changed_count ?? 0) > 0 && !accepted;
  const canGo = preview?.can_continue === true && !needsAnswer && !isBusy;

  const submit = async () => {
    if (!canGo) return;
    setBusy(true);
    setError(null);
    const options: ContinueOptions = {
      scope,
      ...(provider ? { provider_id: provider } : {}),
      ...(steps ? { max_steps: Number(steps) } : {}),
      ...(instruction.trim() ? { instruction: instruction.trim() } : {}),
      ...(JSON.stringify(permissions) !== JSON.stringify(run.permissions) ? { permissions } : {}),
      ...(accepted ? { accept_changes: true } : {}),
    };
    try {
      onContinued(await api.resumeRun(run.id, options));
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  };

  return (
    <Drawer
      isOpen
      title="Continue this task"
      description="Finished agents are not run again. Approvals are asked again."
      onClose={onClose}
      onSubmit={() => void submit()}
      footer={
        <button type="submit" className="btn btn--primary" disabled={!canGo}>
          <Play size={14} aria-hidden /> {isBusy ? "Continuing…" : "Continue"}
        </button>
      }
    >
      <div className="stack">
        {error && (
          <div className="notice notice--error" role="alert">
            {error}
          </div>
        )}
        {!preview && !error && <LoadingState label="Checking what can continue…" rows={3} />}
        {preview && !preview.can_continue && <div className="notice">{preview.why_not}</div>}
        {preview?.can_continue && (
          <>
            {(preview.error || preview.suggestion) && (
              <p>
                {preview.error} <strong>{preview.suggestion}</strong>
              </p>
            )}
            <ul className="package-results" aria-label="What happens to each agent">
              {preview.steps.map((step) => {
                const { Icon, text } = STATE[step.state];
                return (
                  <li key={step.node}>
                    <Icon size={15} aria-hidden />
                    <span>
                      {step.name}: {text}
                    </span>
                  </li>
                );
              })}
            </ul>
            {preview.changed_count > 0 && (
              <fieldset className="form-section">
                <legend className="field__label">
                  {preview.changed_count} file(s) changed since the task stopped
                </legend>
                <p className="mono field__hint">{preview.changed_files.join(", ")}</p>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={accepted}
                    onChange={(e) => setAccepted(e.target.checked)}
                  />
                  <span className="check__label">Continue with the folder as it is now</span>
                </label>
              </fieldset>
            )}
            {!preview.folder_checked && (
              <p className="field__hint">
                Changes made to the folder since the task stopped can’t be told.
              </p>
            )}
            <div className="field">
              <span className="field__label">Model</span>
              <Select
                aria-label="Model"
                value={provider}
                options={[
                  { value: "", label: "The same as before" },
                  ...providers.map((p) => ({ value: p.id, label: `${p.name} · ${p.model}` })),
                ]}
                onChange={setProvider}
              />
            </div>
            <div className="field">
              <span className="field__label">Change applies to</span>
              <Select
                aria-label="Change applies to"
                value={scope}
                options={[
                  { value: "all", label: "Every agent" },
                  { value: "failing", label: "Only the agent that stopped" },
                ]}
                onChange={(value) => setScope(value as "all" | "failing")}
              />
            </div>
            <label className="field">
              <span className="field__label">Step limit (optional)</span>
              <input
                className="input"
                type="number"
                min={1}
                max={200}
                value={steps}
                onChange={(e) => setSteps(e.target.value)}
              />
            </label>
            <label className="field">
              <span className="field__label">Extra instruction (optional)</span>
              <textarea
                className="input"
                rows={3}
                maxLength={4000}
                value={instruction}
                onChange={(e) => setInstruction(e.target.value)}
              />
            </label>
            <PermissionsPicker value={permissions} onChange={setPermissions} isCompact />
          </>
        )}
      </div>
    </Drawer>
  );
}
