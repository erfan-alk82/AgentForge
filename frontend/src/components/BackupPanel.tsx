import { useState } from "react";
import { DatabaseBackup } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { BackupSchedule, BackupState } from "../api/types";
import { useResource } from "../hooks/useResource";
import { toast } from "../lib/toast";
import { LoadError, LoadingState } from "./States";
import { SaveRow, type SaveStatus } from "./ui/SaveRow";
import { Select } from "./ui/Select";

const FREQUENCIES = [
  { value: "", label: "Never" },
  { value: "1", label: "Every hour" },
  { value: "6", label: "Every 6 hours" },
  { value: "24", label: "Every day" },
  { value: "168", label: "Every week" },
];

/** Database backups of the whole installation. Shown to admins. */
export function BackupPanel() {
  const me = useResource(api.me);
  if (!me.data?.is_admin) return null;
  return <BackupSection />;
}

function BackupSection() {
  const stored = useResource(api.getBackups, 30_000);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const state = stored.data;

  const backUp = async () => {
    setRunning(true);
    setError(null);
    try {
      await api.backUpNow();
      toast("Backup saved");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      await stored.reload();
      setRunning(false);
    }
  };

  return (
    <section className="split" aria-labelledby="backup-title">
      <div className="split__intro">
        <h3 className="panel__title" id="backup-title">
          <DatabaseBackup size={16} aria-hidden /> Backups
        </h3>
        <p className="field__hint">
          A copy of the whole database. It holds everyone’s chats and tasks, and your keys and
          tokens in encrypted form, so keep it private.
        </p>
        <p className="field__hint">
          The encryption key is not in the backup and you need it to restore: keep your
          AGENTFORGE_SECRET_KEY, the secret.key file in the data folder, or the entry in your
          system’s key store. To restore, stop AgentForge and run agentforge restore with the file.
        </p>
      </div>
      <div className="split__body panel stack">
        {!state && !stored.error && <LoadingState label="Loading backups…" />}
        {!state && stored.error && <LoadError message={stored.error} onRetry={stored.reload} />}
        {state && !state.supported && <p dir="auto">{state.reason}</p>}
        {state?.supported && (
          <>
            <LastBackup state={state} />
            <div className="form-actions">
              <button
                type="button"
                className="btn"
                disabled={running}
                aria-busy={running}
                onClick={() => void backUp()}
              >
                {running ? "Backing up…" : "Back up now"}
              </button>
            </div>
            {error && (
              <p dir="auto" className="field__error" role="alert">
                {error}
              </p>
            )}
            <ScheduleForm
              key={`${state.schedule.every_hours}:${state.schedule.keep}`}
              schedule={state.schedule}
              onSaved={stored.reload}
            />
          </>
        )}
      </div>
    </section>
  );
}

function LastBackup({ state }: { state: BackupState }) {
  const { last, folder } = state;
  const when = (iso: string) => new Date(iso).toLocaleString();
  return (
    <div>
      {last.ok === false && last.at && (
        <p className="field__error" role="alert">
          The backup on {when(last.at)} failed: {last.error}
        </p>
      )}
      <p>
        {last.last_success_at
          ? `Last backup: ${when(last.last_success_at)}`
          : "No backup has been made from here yet."}
      </p>
      <p className="field__hint">
        Saved to <span className="mono">{folder}</span>
      </p>
    </div>
  );
}

function ScheduleForm({
  schedule,
  onSaved,
}: {
  schedule: BackupSchedule;
  onSaved: () => unknown;
}) {
  const saved = String(schedule.every_hours ?? "");
  const [every, setEvery] = useState(saved);
  const [keep, setKeep] = useState(String(schedule.keep));
  const [status, setStatus] = useState<SaveStatus>("idle");
  const [error, setError] = useState<string | null>(null);
  const options = FREQUENCIES.some((option) => option.value === saved)
    ? FREQUENCIES
    : [...FREQUENCIES, { value: saved, label: `Every ${saved} hours` }];

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setStatus("saving");
    try {
      await api.setBackupSchedule({
        every_hours: every ? Number(every) : null,
        keep: Number(keep),
      });
      setStatus("saved");
      await onSaved();
      toast("Backup schedule saved");
    } catch (err) {
      setError(errorMessage(err));
      setStatus("idle");
    }
  };

  return (
    <form className="stack" onSubmit={(event) => void save(event)}>
      <div className="field">
        <span className="field__label" id="backup-every">
          Back up automatically
        </span>
        <Select
          aria-labelledby="backup-every"
          value={every}
          options={options}
          onChange={(value) => {
            setEvery(value);
            setStatus("idle");
          }}
        />
      </div>
      <label className="field">
        <span className="field__label">Backups to keep</span>
        <input
          className="input"
          type="number"
          required
          min={1}
          max={100}
          step={1}
          value={keep}
          onChange={(event) => {
            setKeep(event.target.value);
            setStatus("idle");
          }}
        />
        <span className="field__hint">
          Older ones made here are deleted. Backups made before upgrades or from the command line
          are left alone.
        </span>
      </label>
      {error && (
        <p dir="auto" className="field__error" role="alert">
          {error}
        </p>
      )}
      <SaveRow
        status={status}
        isDirty={every !== saved || keep !== String(schedule.keep)}
        label="Save schedule"
      />
    </form>
  );
}
