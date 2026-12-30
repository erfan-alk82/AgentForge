import { useCallback, useId, useState } from "react";
import { Tag } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { LabelRule, LabelStatus, Provider } from "../api/types";
import { useResource } from "../hooks/useResource";
import { toast } from "../lib/toast";
import { Drawer } from "./Drawer";
import { LoadError, LoadingState } from "./States";
import { Select } from "./ui/Select";

/** Whether a labelled issue of this repository starts a task by itself. */
export function LabelStart({ repo }: { repo: string }) {
  const [isOpen, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="btn" onClick={() => setOpen(true)}>
        <Tag size={16} aria-hidden /> Start from label
      </button>
      {isOpen && <LabelDrawer repo={repo} onClose={() => setOpen(false)} />}
    </>
  );
}

function LabelDrawer({ repo, onClose }: { repo: string; onClose: () => void }) {
  const load = useCallback(() => Promise.all([api.labelRule(repo), api.listProviders()]), [repo]);
  const loaded = useResource(load);
  const description =
    "Only a label set by someone who can write to the repository counts. Tasks run as you and " +
    "ask before they change anything.";
  if (!loaded.data) {
    return (
      <Drawer isOpen title={`Start from label: ${repo}`} onClose={onClose}>
        {loaded.error ? (
          <LoadError message={loaded.error} onRetry={() => void loaded.reload()} />
        ) : (
          <LoadingState label="Loading" />
        )}
      </Drawer>
    );
  }
  const [status, providers] = loaded.data;
  return (
    <LabelForm
      repo={repo}
      status={status}
      providers={providers}
      description={description}
      onClose={onClose}
    />
  );
}

type FormProps = {
  repo: string;
  status: LabelStatus;
  providers: Provider[];
  description: string;
  onClose: () => void;
};

function LabelForm({ repo, status, providers, description, onClose }: FormProps) {
  const id = useId();
  const [rule, setRule] = useState<LabelRule>({
    enabled: status.enabled,
    label: status.label,
    provider_id: status.provider_id || providers[0]?.id || "",
    per_day: status.per_day,
    mode: status.mode ?? "start",
    tokens_per_day: status.tokens_per_day ?? 0,
    progress_comment: status.progress_comment ?? false,
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.saveLabelRule(repo, rule);
      toast("Saved");
      onClose();
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  };

  return (
    <Drawer
      isOpen
      title={`Start from label: ${repo}`}
      description={description}
      onClose={onClose}
      onSubmit={() => void save()}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn btn--primary" disabled={busy} aria-busy={busy}>
            {busy ? "Saving…" : "Save"}
          </button>
        </>
      }
    >
      <label className="check">
        <input
          type="checkbox"
          checked={rule.enabled}
          onChange={(e) => setRule({ ...rule, enabled: e.target.checked })}
        />
        <span className="check__label">Start a task for labelled issues</span>
      </label>
      <label className="field">
        <span className="field__label">Label</span>
        <input
          className="input"
          value={rule.label}
          required
          onChange={(e) => setRule({ ...rule, label: e.target.value })}
        />
      </label>
      <div className="field">
        <label className="field__label" htmlFor={`${id}-provider`}>
          Model provider
        </label>
        <Select
          id={`${id}-provider`}
          className="input"
          value={rule.provider_id}
          options={providers.map((p) => ({ value: p.id, label: p.name }))}
          onChange={(provider_id) => setRule({ ...rule, provider_id })}
        />
      </div>
      <div className="field">
        <label className="field__label" htmlFor={`${id}-mode`}>
          What happens
        </label>
        <Select
          id={`${id}-mode`}
          className="input"
          value={rule.mode ?? "start"}
          options={[
            { value: "start", label: "Start a task" },
            { value: "board", label: "Only add it to the task board" },
          ]}
          onChange={(mode) => setRule({ ...rule, mode: mode as LabelRule["mode"] })}
        />
      </div>
      <label className="field">
        <span className="field__label">Tasks per day, at most</span>
        <input
          className="input"
          type="number"
          min={1}
          max={20}
          value={rule.per_day}
          onChange={(e) => setRule({ ...rule, per_day: Number(e.target.value) })}
        />
      </label>
      <label className="field">
        <span className="field__label">Tokens per day, at most (0: no limit)</span>
        <input
          className="input"
          type="number"
          min={0}
          value={rule.tokens_per_day}
          onChange={(e) => setRule({ ...rule, tokens_per_day: Number(e.target.value) })}
        />
      </label>
      <label className="check">
        <input
          type="checkbox"
          checked={rule.progress_comment}
          onChange={(e) => setRule({ ...rule, progress_comment: e.target.checked })}
        />
        <span className="check__label">
          Keep one progress comment on the issue (needs “Comment: allowed”)
        </span>
      </label>
      {rule.progress_comment && (
        <p className="field__hint">
          It says one of: “AgentForge is working on this.”, “… is waiting for a person’s
          approval.”, “… finished its task. A person reviews the result next.” or “…’s task
          stopped before finishing.”
        </p>
      )}
      {status.last && (
        <p className="field__hint">
          {status.last} Started today: {status.started_today}.
        </p>
      )}
      {error && (
        <div className="notice notice--error" role="alert">
          {error}
        </div>
      )}
    </Drawer>
  );
}
