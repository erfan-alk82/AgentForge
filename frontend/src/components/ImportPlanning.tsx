import { useCallback, useId, useState, type FormEvent } from "react";
import { api, errorMessage } from "../api/client";
import { useResource } from "../hooks/useResource";
import { toast } from "../lib/toast";
import { LoadError, LoadingState } from "./States";
import { Select } from "./ui/Select";

/** A milestone or an epic as tasks on the board. Nothing starts by itself. */
export function ImportPlanning({ repo }: { repo: string }) {
  return (
    <details className="panel disclosure">
      <summary>Import a milestone or epic</summary>
      <ImportForm repo={repo} />
    </details>
  );
}

function ImportForm({ repo }: { repo: string }) {
  const id = useId();
  const load = useCallback(() => Promise.all([api.planning(repo), api.listProviders()]), [repo]);
  const loaded = useResource(load);
  const [milestone, setMilestone] = useState("");
  const [epic, setEpic] = useState("");
  const [provider, setProvider] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!loaded.data) {
    return loaded.error ? (
      <LoadError message={loaded.error} onRetry={() => void loaded.reload()} />
    ) : (
      <LoadingState label="Loading" />
    );
  }
  const [planning, providers] = loaded.data;
  if (!planning?.milestones) return null;
  const chosen = provider || providers[0]?.id || "";

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const tasks = await api.importPlanning(repo, {
        provider_id: chosen,
        ...(epic ? { epic: Number(epic) } : { milestone: Number(milestone) }),
      });
      toast(`${tasks.length} tasks on the board`);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="stack" onSubmit={(e) => void submit(e)} aria-label="Import planning">
      <div className="field">
        <label className="field__label" htmlFor={`${id}-milestone`}>
          Milestone
        </label>
        <Select
          id={`${id}-milestone`}
          className="input"
          value={milestone}
          options={[
            { value: "", label: planning.milestones.length ? "Choose one" : "No open milestones" },
            ...planning.milestones.map((m) => ({
              value: String(m.number),
              label: `${m.title} (${m.open_issues} open)`,
            })),
          ]}
          onChange={(value) => {
            setMilestone(value);
            setEpic("");
          }}
        />
      </div>
      <label className="field">
        <span className="field__label">Or an epic: its issue number</span>
        <input
          className="input"
          type="number"
          min={1}
          value={epic}
          onChange={(e) => {
            setEpic(e.target.value);
            setMilestone("");
          }}
        />
      </label>
      <div className="field">
        <label className="field__label" htmlFor={`${id}-provider`}>
          Model provider
        </label>
        <Select
          id={`${id}-provider`}
          className="input"
          value={chosen}
          options={providers.map((p) => ({ value: p.id, label: p.name }))}
          onChange={setProvider}
        />
      </div>
      {error && (
        <div dir="auto" className="notice notice--error" role="alert">
          {error}
        </div>
      )}
      <div className="form-actions">
        <button type="submit" className="btn" disabled={busy || !chosen || !(milestone || epic)}>
          {busy ? "Importing…" : "Add to the task board"}
        </button>
      </div>
      {planning.projects && planning.projects.length > 0 && (
        <p className="field__hint">
          GitHub Projects (read only):{" "}
          {planning.projects.map((p) => (
            <a key={p.number} href={p.url} target="_blank" rel="noreferrer">
              {p.title}{" "}
            </a>
          ))}
        </p>
      )}
    </form>
  );
}
