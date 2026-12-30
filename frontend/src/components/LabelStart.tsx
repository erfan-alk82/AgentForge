import { useCallback, useId, useState } from "react";
import { AlertTriangle, Tag } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { LabelRule, LabelStatus, Provider } from "../api/types";
import { useResource } from "../hooks/useResource";
import { routeHref } from "../hooks/useHashRoute";
import { modelLabel } from "../lib/format";
import { toast } from "../lib/toast";
import { Drawer } from "./Drawer";
import { LoadError, LoadingState } from "./States";
import { NumberField, numberProblem } from "./ui/NumberField";
import { Select } from "./ui/Select";

const PER_DAY = { min: 1, max: 20 };

/** Whether a labelled issue of this repository starts a task by itself. */
export function LabelStart({ repo, onClosed }: { repo: string; onClosed?: () => void }) {
  const [isOpen, setOpen] = useState(false);
  const close = () => {
    setOpen(false);
    onClosed?.();
  };
  return (
    <>
      <button type="button" className="btn" onClick={() => setOpen(true)}>
        <Tag size={16} aria-hidden /> Start from label
      </button>
      {isOpen && <LabelDrawer repo={repo} onClose={close} />}
    </>
  );
}

function LabelDrawer({ repo, onClose }: { repo: string; onClose: () => void }) {
  const load = useCallback(
    () => Promise.all([api.labelRule(repo), api.listProviders()]),
    [repo],
  );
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
          <LoadingState label="Loading the label settings" />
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

type Draft = Omit<LabelRule, "per_day"> & { per_day: number | null };

type FormProps = {
  repo: string;
  status: LabelStatus;
  providers: Provider[];
  description: string;
  onClose: () => void;
};

function LabelForm({ repo, status, providers, description, onClose }: FormProps) {
  const id = useId();
  const [rule, setRule] = useState<Draft>({
    enabled: status.enabled,
    label: status.label,
    provider_id: status.provider_id || providers[0]?.id || "",
    per_day: status.per_day,
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [wasTried, setTried] = useState(false);
  const labelError = wasTried && !rule.label.trim() ? "Enter the name of the label." : null;

  const save = async () => {
    setTried(true);
    if (busy || !rule.label.trim() || numberProblem(rule.per_day, PER_DAY)) return;
    setBusy(true);
    setError(null);
    try {
      await api.saveLabelRule(repo, { ...rule, label: rule.label.trim() } as LabelRule);
      toast(rule.enabled ? `Issues labelled “${rule.label.trim()}” start tasks` : "Start from label is off");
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
          <button type="submit" className="btn btn--primary" disabled={busy || providers.length === 0} aria-busy={busy}>
            {busy ? "Saving…" : "Save"}
          </button>
        </>
      }
    >
      {providers.length === 0 && (
        <div className="notice">
          <AlertTriangle size={16} aria-hidden />
          <span>
            Tasks need a model. <a href={routeHref.providers}>Add an AI provider</a> first.
          </span>
        </div>
      )}
      <label className="check">
        <input
          type="checkbox"
          checked={rule.enabled}
          onChange={(e) => setRule({ ...rule, enabled: e.target.checked })}
        />
        <span className="check__label">Start a task for labelled issues</span>
      </label>
      <div className="field">
        <label className="field__label" htmlFor={`${id}-label`}>
          Label
        </label>
        <input
          id={`${id}-label`}
          className="input"
          value={rule.label}
          aria-invalid={Boolean(labelError)}
          aria-describedby={labelError ? `${id}-label-error` : undefined}
          onChange={(e) => setRule({ ...rule, label: e.target.value })}
        />
        {labelError && (
          <span className="field__error" id={`${id}-label-error`} role="alert">
            {labelError}
          </span>
        )}
      </div>
      <div className="field">
        <label className="field__label" htmlFor={`${id}-provider`}>
          Model
        </label>
        <Select
          id={`${id}-provider`}
          value={rule.provider_id}
          options={providers.map((p) => ({ value: p.id, label: modelLabel(p.name, p.model) }))}
          onChange={(provider_id) => setRule({ ...rule, provider_id })}
        />
      </div>
      <NumberField
        label="Tasks per day, at most"
        value={rule.per_day}
        onChange={(per_day) => setRule({ ...rule, per_day })}
        {...PER_DAY}
      />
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
