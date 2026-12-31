import { useId, useState } from "react";
import { api, errorMessage } from "../api/client";
import type { Project, Provider } from "../api/types";
import { useResource } from "../hooks/useResource";
import { TIERS } from "../lib/tiers";
import { LoadError } from "./States";
import { SaveRow, type SaveStatus } from "./ui/SaveRow";
import { Select } from "./ui/Select";
import { modelLabel } from "../lib/format";

/** Which model serves each tier in the current project. Shown to its owner. */
export function ModelTiersPanel() {
  const projects = useResource(api.projects);
  const providers = useResource(api.listProviders);
  const current = Array.isArray(projects.data)
    ? projects.data.find((project) => project.current)
    : undefined;
  if (current?.role !== "owner") return null;
  if (providers.error && !providers.data) {
    return (
      <LoadError
        message={`Couldn’t load the models for the tiers. ${providers.error}`}
        onRetry={providers.reload}
      />
    );
  }
  if (!Array.isArray(providers.data)) return null;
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
  const id = useId();
  const [mapping, setMapping] = useState(project.tier_providers ?? {});
  const [status, setStatus] = useState<SaveStatus>("idle");
  const [error, setError] = useState<string | null>(null);

  const stored = project.tier_providers ?? {};
  const isDirty = TIERS.some((tier) => (mapping[tier.value] ?? "") !== (stored[tier.value] ?? ""));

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
        <h3 className="panel__title" id="tiers-title">
          Model tiers
        </h3>
        <p className="field__hint">
          Agents and tasks ask for a tier. Choose which model answers each one in {project.name}.
        </p>
      </div>
      <form className="split__body panel stack" onSubmit={(event) => void save(event)}>
        {TIERS.map((tier) => (
          <div className="field" key={tier.value}>
            <label dir="auto" className="field__label" htmlFor={`${id}-${tier.value}`}>
              {tier.label}
            </label>
            <Select
              id={`${id}-${tier.value}`}
              value={mapping[tier.value] ?? ""}
              placeholder="Pick automatically"
              options={[
                { value: "", label: "Pick automatically" },
                ...providers.map((provider) => ({
                  value: provider.id,
                  label: modelLabel(provider.name, provider.model),
                })),
              ]}
              onChange={(providerId) => {
                const next = { ...mapping };
                if (providerId) next[tier.value] = providerId;
                else delete next[tier.value];
                setMapping(next);
                setStatus("idle");
              }}
            />
          </div>
        ))}
        {error && (
          <p dir="auto" className="field__error" role="alert">
            {error}
          </p>
        )}
        <SaveRow status={status} isDirty={isDirty} label="Save model tiers" />
      </form>
    </section>
  );
}
