import { useState } from "react";
import { api, errorMessage } from "../api/client";
import type { Project, Provider } from "../api/types";
import { useResource } from "../hooks/useResource";
import { TIERS } from "../lib/tiers";

/** Which model serves each tier in the current project. Shown to its owner. */
export function ModelTiersPanel() {
  const projects = useResource(api.projects);
  const providers = useResource(api.listProviders);
  const current = Array.isArray(projects.data)
    ? projects.data.find((project) => project.current)
    : undefined;
  if (current?.role !== "owner" || !Array.isArray(providers.data)) return null;
  return (
    <ModelTiersForm
      key={current.id}
      project={current}
      providers={providers.data}
      onSaved={projects.reload}
    />
  );
}

function ModelTiersForm({
  project,
  providers,
  onSaved,
}: {
  project: Project;
  providers: Provider[];
  onSaved: () => unknown;
}) {
  const [mapping, setMapping] = useState(project.tier_providers ?? {});
  const [status, setStatus] = useState<"idle" | "saving" | "saved">("idle");
  const [error, setError] = useState<string | null>(null);

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setStatus("saving");
    // A tier that points at a removed provider is dropped rather than rejected.
    const kept = Object.fromEntries(
      Object.entries(mapping).filter(([, id]) => providers.some((p) => p.id === id)),
    );
    try {
      await api.setTierProviders(project.id, kept);
      setStatus("saved");
      await onSaved();
    } catch (err) {
      setStatus("idle");
      setError(errorMessage(err));
    }
  };

  return (
    <section className="split" aria-labelledby="tiers-title">
      <div className="split__intro">
        <h2 className="panel__title" id="tiers-title">
          Model tiers
        </h2>
        <p className="field__hint">
          Agents and tasks ask for a tier. Choose which model answers each one in {project.name}.
        </p>
      </div>
      <form className="split__body panel stack" onSubmit={(event) => void save(event)}>
        {TIERS.map((tier) => (
          <label className="field" key={tier.value}>
            <span className="field__label">{tier.label}</span>
            <select
              className="input"
              value={mapping[tier.value] ?? ""}
              onChange={(event) => {
                const next = { ...mapping };
                if (event.target.value) next[tier.value] = event.target.value;
                else delete next[tier.value];
                setMapping(next);
                setStatus("idle");
              }}
            >
              <option value="">Pick automatically</option>
              {providers.map((provider) => (
                <option key={provider.id} value={provider.id}>
                  {provider.name} ({provider.model})
                </option>
              ))}
            </select>
          </label>
        ))}
        {error && (
          <p className="field__error" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions">
          <button className="btn btn--primary" type="submit" disabled={status === "saving"}>
            {status === "saving" ? "Saving…" : "Save model tiers"}
          </button>
          <span role="status" className="field__hint">
            {status === "saved" ? "Saved." : ""}
          </span>
        </div>
      </form>
    </section>
  );
}
