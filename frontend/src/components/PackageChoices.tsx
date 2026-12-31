import { useId, useState } from "react";
import type {
  PackageChange,
  PackageChoice,
  PackageInstallOptions,
  PackagePreview,
  Provider,
} from "../api/types";
import { modelLabel } from "../lib/format";
import { PackageNeeds } from "./PackageNeeds";
import { Select } from "./ui/Select";

const CHOICES: { value: PackageChoice; label: string }[] = [
  { value: "keep", label: "Keep mine" },
  { value: "theirs", label: "Take the package’s" },
  { value: "both", label: "Keep both" },
];

const MIXED = "mixed";

/** What to take from a package, what to do with your edits, and which models to use. */
export function usePackageChoices() {
  const [skipped, setSkipped] = useState<string[]>([]);
  const [choices, setChoices] = useState<Record<string, PackageChoice>>({});
  const [models, setModels] = useState<Record<string, string>>({});
  const reset = () => {
    setSkipped([]);
    setChoices({});
    setModels({});
  };

  const options = (preview: PackagePreview): PackageInstallOptions => {
    const { agents, workflows } = preview.package;
    const chosen = (kind: "agent" | "workflow", keys: string[]) =>
      keys.filter((key) => !skipped.includes(`${kind}:${key}`));
    const picked = (kind: "agent" | "workflow") =>
      Object.fromEntries(
        Object.entries(choices)
          .filter(([id]) => id.startsWith(`${kind}:`))
          .map(([id, choice]) => [id.slice(kind.length + 1), choice]),
      );
    return {
      ...(skipped.length
        ? {
            agents: chosen("agent", agents.map((a) => a.key)),
            workflows: chosen("workflow", workflows.map((w) => w.key)),
          }
        : {}),
      agent_choices: picked("agent"),
      workflow_choices: picked("workflow"),
      models: Object.fromEntries(Object.entries(models).filter(([, value]) => value)),
    };
  };

  /** Edited items that still need an answer before anything is written. */
  const unanswered = (preview: PackagePreview) => {
    const open = (kind: string, changes: PackageChange[]) =>
      changes.filter(
        (c) =>
          c.edited &&
          c.fields.length > 0 &&
          !skipped.includes(`${kind}:${c.key}`) &&
          !choices[`${kind}:${c.key}`],
      );
    return preview.installed
      ? [...open("agent", preview.installed.agents), ...open("workflow", preview.installed.workflows)]
      : [];
  };

  return { skipped, setSkipped, choices, setChoices, models, setModels, reset, options, unanswered };
}

function describeChange(change: PackageChange): string {
  if (change.status === "new") return "New";
  if (change.status === "removed") return "No longer in the package; stays as it is";
  if (change.status === "unchanged") return "No changes";
  return `Changes ${change.fields.join(", ")}`;
}

export function PackageChoices({
  preview,
  providers,
  state,
}: {
  preview: PackagePreview;
  providers: readonly Provider[];
  state: ReturnType<typeof usePackageChoices>;
}) {
  const id = useId();
  const { agents, workflows } = preview.package;
  const installed = preview.installed;
  const items = [
    ...workflows.map((w) => ({ kind: "workflow" as const, key: w.key, name: w.name })),
    ...agents.map((a) => ({ kind: "agent" as const, key: a.key, name: a.name })),
  ];
  const changeOf = (kind: "agent" | "workflow", key: string) =>
    (kind === "agent" ? installed?.agents : installed?.workflows)?.find((c) => c.key === key);
  const modelOptions = [
    { value: "", label: "Keep or use the default" },
    ...providers.map((p) => ({ value: p.id, label: modelLabel(p.name, p.model) })),
  ];
  const picked = new Set(agents.map((a) => state.models[a.key] ?? ""));
  const isMixed = picked.size > 1;
  const setAll = (value: string) =>
    state.setModels(Object.fromEntries(agents.map((a) => [a.key, value])));

  return (
    <fieldset className="form-section">
      <legend className="field__label">
        {installed ? `What changes from version ${installed.version}` : "What to install"}
      </legend>
      {providers.length > 0 && agents.length > 1 && (
        <div className="field">
          <span className="field__hint">Model for all agents</span>
          <Select
            aria-label="Model for all agents"
            value={isMixed ? MIXED : ([...picked][0] ?? "")}
            options={isMixed ? [{ value: MIXED, label: "Different models" }, ...modelOptions] : modelOptions}
            onChange={(value) => value !== MIXED && setAll(value)}
          />
        </div>
      )}
      <ul className="package-choices">
        {items.map(({ kind, key, name }) => {
          const ref = `${kind}:${key}`;
          const change = changeOf(kind, key);
          const taken = !state.skipped.includes(ref);
          return (
            <li key={ref}>
              <div className="stack">
                <label className="check">
                  <input
                    type="checkbox"
                    checked={taken}
                    onChange={() =>
                      state.setSkipped((list) =>
                        taken ? [...list, ref] : list.filter((x) => x !== ref),
                      )
                    }
                  />
                  <span className="check__label">
                    {name} <span className="field__hint">{kind}</span>
                  </span>
                </label>
                {change && (
                  <span className="field__hint">
                    {describeChange(change)}
                    {change.added_tools.length > 0 && (
                      <strong> · more tools: {change.added_tools.join(", ")}</strong>
                    )}
                  </span>
                )}
                {taken && change?.edited && change.fields.length > 0 && (
                  <Select
                    id={`${id}-${ref}`}
                    aria-label={`You changed ${name}`}
                    value={state.choices[ref] ?? ""}
                    options={[{ value: "", label: "You changed this. Choose…" }, ...CHOICES]}
                    onChange={(value) =>
                      state.setChoices((all) => ({ ...all, [ref]: value as PackageChoice }))
                    }
                  />
                )}
                {taken && kind === "agent" && providers.length > 0 && (
                  <Select
                    aria-label={`Model for ${name}`}
                    value={state.models[key] ?? ""}
                    options={modelOptions}
                    onChange={(value) => state.setModels((all) => ({ ...all, [key]: value }))}
                  />
                )}
              </div>
            </li>
          );
        })}
      </ul>
      {installed?.skills?.some((s) => s.status !== "unchanged") && (
        <div className="stack">
          <span className="field__label">Skills</span>
          <ul className="package-results">
            {installed.skills
              .filter((skill) => skill.status !== "unchanged")
              .map((skill) => (
                <li key={skill.key}>
                  <strong dir="auto">{skill.name}</strong>{" "}
                  <span className="field__hint">
                    {describeChange(skill)}
                    {skill.edited && " · you changed it"}
                  </span>
                </li>
              ))}
          </ul>
          {installed.skills.some((s) => s.edited && s.status === "changed") && (
            <span className="field__hint">
              A skill you changed is replaced only when every agent using it takes the package&rsquo;s.
            </span>
          )}
        </div>
      )}
      <PackageNeeds missing={preview.missing} />
      <p className="field__hint">
        A workflow brings the agents it needs. A package never installs or starts an MCP server.
      </p>
    </fieldset>
  );
}
