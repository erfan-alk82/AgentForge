import { useEffect, useId, useRef, useState } from "react";
import { useDiscardGuard } from "../hooks/useDiscardGuard";
import { Lock, Sparkles } from "lucide-react";
import { errorMessage } from "../api/client";
import type {
  Agent,
  AgentInput,
  AgentRole,
  ModelTier,
  Provider,
  Skill,
  ToolInfo,
} from "../api/types";
import { routeHref } from "../hooks/useHashRoute";
import { hasRequirements, NO_REQUIREMENTS, STARTER_REQUIREMENTS } from "../lib/requirements";
import { TIERS } from "../lib/tiers";
import { AgentModelSettings } from "./AgentModelSettings";
import { Drawer } from "./Drawer";
import { CharCount } from "./ui/CharCount";
import { ModelRequirementsFields } from "./ModelRequirementsFields";
import { Select } from "./ui/Select";
import { modelLabel } from "../lib/format";

type Props = {
  /** The agent to edit, a blank draft for a new one, or null when closed. */
  agent: Agent | AgentInput | null;
  providers: readonly Provider[];
  tools: readonly ToolInfo[];
  skills: readonly Skill[];
  onSave: (input: AgentInput) => Promise<void>;
  onClose: () => void;
};

const ROLES: { value: AgentRole; label: string; hint: string }[] = [
  { value: "planner", label: "Planner", hint: "Breaks work into steps. Always read-only." },
  { value: "executor", label: "Executor", hint: "Does the work. Changes still need your approval." },
  { value: "reviewer", label: "Reviewer", hint: "Checks the result. Always read-only." },
];

const READ_ONLY_ROLES = new Set<AgentRole>(["planner", "reviewer"]);

function toInput(agent: Agent | AgentInput): AgentInput {
  return {
    name: agent.name,
    role: agent.role,
    provider_id: agent.provider_id,
    instructions: agent.instructions,
    tools: agent.tools,
    max_steps: agent.max_steps,
    description: agent.description ?? "",
    skills: agent.skills ?? [],
    requirements: agent.requirements ?? NO_REQUIREMENTS,
    params: agent.params ?? {},
    fallback_provider_ids: agent.fallback_provider_ids ?? [],
    tier: agent.tier ?? "default",
  };
}

const PICK = "__pick";

const toggle = (list: readonly string[], item: string) =>
  list.includes(item) ? list.filter((x) => x !== item) : [...list, item];

export function AgentEditor({ agent, providers, tools, skills, onSave, onClose }: Props) {
  const id = useId();
  const [draft, setDraft] = useState<AgentInput | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isNameInvalid, setNameInvalid] = useState(false);
  const [isSaving, setSaving] = useState(false);
  const [isPicking, setPicking] = useState(false);
  const [areRequirementsValid, setRequirementsValid] = useState(true);
  // What is in the turns field while it is being typed; it may be empty for a moment.
  const [stepsText, setStepsText] = useState<string | null>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const errorRef = useRef<HTMLParagraphElement>(null);
  const isDirty =
    agent !== null && draft !== null && JSON.stringify(draft) !== JSON.stringify(toInput(agent));
  const close = useDiscardGuard(isDirty, onClose, isSaving);

  useEffect(() => errorRef.current?.focus(), [error]);

  useEffect(() => {
    setDraft(agent ? toInput(agent) : null);
    setError(null);
    setNameInvalid(false);
    setPicking(Boolean(agent && !agent.provider_id && hasRequirements(agent.requirements)));
    setRequirementsValid(true);
    setStepsText(null);
  }, [agent]);

  const update = (patch: Partial<AgentInput>) => setDraft((d) => (d ? { ...d, ...patch } : d));
  const changeModel = (value: string) => {
    const picking = value === PICK;
    setPicking(picking);
    setRequirementsValid(true);
    update({
      provider_id: picking ? null : value || null,
      ...(picking && draft && !hasRequirements(draft.requirements)
        ? { requirements: STARTER_REQUIREMENTS }
        : {}),
    });
  };
  const isReadOnly = draft ? READ_ONLY_ROLES.has(draft.role) : false;
  const isExisting = agent !== null && "id" in agent;

  const save = async () => {
    if (!draft) return;
    if (!draft.name.trim()) {
      setNameInvalid(true);
      nameRef.current?.focus();
      return;
    }
    if (isPicking && !areRequirementsValid) return;
    if (isPicking && !hasRequirements(draft.requirements)) {
      setError("Choose at least one requirement, or use the task's model.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await onSave({
        ...draft,
        name: draft.name.trim(),
        description: draft.description.trim(),
        requirements: isPicking ? draft.requirements : NO_REQUIREMENTS,
      });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const groups = [
    { label: "Workspace tools", items: tools.filter((t) => !t.integration) },
    { label: "GitHub tools", items: tools.filter((t) => t.integration === "github") },
  ];
  // Every agent gets these; shown so it's clear agents can read and record memory.
  const memoryTools = tools.filter((t) => t.integration === "memory");

  return (
    <Drawer
      isOpen={draft !== null}
      title={isExisting && agent ? `Edit ${agent.name}` : "New agent"}
      description="Who this agent is, which model it uses and what it may touch."
      onClose={() => void close()}
      onSubmit={() => void save()}
      size="lg"
      footer={
        <>
          <button type="button" className="btn btn--ghost" onClick={() => void close()}>
            Cancel
          </button>
          <button type="submit" className="btn btn--primary" disabled={isSaving} aria-busy={isSaving}>
            {isSaving ? "Saving…" : isExisting ? "Save changes" : "Create agent"}
          </button>
        </>
      }
    >
      {draft && (
        <>
          {error && (
            <p dir="auto" className="notice notice--error" role="alert" ref={errorRef} tabIndex={-1}>
              {error}
            </p>
          )}
          <section className="form-section" aria-labelledby={`${id}-who`}>
            <h3 className="form-section__title" id={`${id}-who`}>
              Identity
            </h3>
            <div className="form-grid">
              <div className="field">
                <label className="field__label" htmlFor={`${id}-name`}>
                  Name
                </label>
                <input
                  ref={nameRef}
                  id={`${id}-name`}
                  className="input"
                  value={draft.name}
                  maxLength={60}
                  aria-invalid={isNameInvalid}
                  aria-describedby={isNameInvalid ? `${id}-name-error` : undefined}
                  onChange={(e) => {
                    update({ name: e.target.value });
                    setNameInvalid(false);
                  }}
                />
                {isNameInvalid && (
                  <span className="field__error" id={`${id}-name-error`}>
                    Give the agent a name.
                  </span>
                )}
              </div>
              <div className="field">
                <label className="field__label" htmlFor={`${id}-role`}>
                  Role
                </label>
                <Select
                  id={`${id}-role`}
                  value={draft.role}
                  options={ROLES.map((r) => ({ value: r.value, label: r.label }))}
                  onChange={(next) => update({ role: next as AgentRole })}
                  aria-describedby={`${id}-role-hint`}
                />
                <span className="field__hint" id={`${id}-role-hint`}>
                  {ROLES.find((r) => r.value === draft.role)?.hint}
                </span>
              </div>
              <div className="field form-grid__full">
                <label className="field__label" htmlFor={`${id}-description`}>
                  Short description <span className="field__hint">· optional</span>
                </label>
                <input
                  id={`${id}-description`}
                  className="input"
                  value={draft.description}
                  maxLength={300}
                  placeholder="e.g. Python backend specialist"
                  onChange={(e) => update({ description: e.target.value })}
                />
              </div>
            </div>
          </section>

          <section className="form-section" aria-labelledby={`${id}-model`}>
            <h3 className="form-section__title" id={`${id}-model`}>
              Model and limits
            </h3>
            <div className="form-grid">
              <div className="field">
                <label className="field__label" htmlFor={`${id}-provider`}>
                  Model
                </label>
                <Select
                  id={`${id}-provider`}
                  value={draft.provider_id ?? (isPicking ? PICK : "")}
                  options={[
                    { value: "", label: "Use the task's model" },
                    { value: PICK, label: "Pick by requirements" },
                    ...providers.map((p) => ({ value: p.id, label: modelLabel(p.name, p.model) })),
                  ]}
                  onChange={changeModel}
                />
              </div>
              {isPicking && (
                <ModelRequirementsFields
                  value={draft.requirements}
                  onChange={(requirements) => update({ requirements })}
                  onValidityChange={setRequirementsValid}
                />
              )}
              <div className="field">
                <label className="field__label" htmlFor={`${id}-tier`}>
                  Model tier
                </label>
                <Select
                  id={`${id}-tier`}
                  value={draft.tier ?? "default"}
                  options={[{ value: "default", label: "None: use the model above" }, ...TIERS]}
                  onChange={(tier) => update({ tier: tier as ModelTier })}
                />
                <span className="field__hint">Replaces the choice above.</span>
              </div>
              <div className="field">
                <label className="field__label" htmlFor={`${id}-steps`}>
                  Max turns
                </label>
                <input
                  id={`${id}-steps`}
                  className="input"
                  type="number"
                  min={1}
                  max={100}
                  value={stepsText ?? draft.max_steps}
                  onChange={(e) => {
                    setStepsText(e.target.value);
                    const turns = Math.trunc(Number(e.target.value));
                    if (turns >= 1) update({ max_steps: Math.min(100, turns) });
                  }}
                  onBlur={() => setStepsText(null)}
                />
              </div>
              <div className="field form-grid__full">
                <label className="field__label" htmlFor={`${id}-instructions`}>
                  Instructions
                </label>
                <textarea
                  id={`${id}-instructions`}
                  className="textarea textarea--short"
                  value={draft.instructions}
                  maxLength={4000}
                  onChange={(e) => update({ instructions: e.target.value })}
                  placeholder="How this agent should work, e.g. “Write docstrings and keep functions small.”"
                />
                <CharCount length={draft.instructions.length} max={4000} />
              </div>
            </div>
          </section>

          <AgentModelSettings
            params={draft.params ?? {}}
            fallbacks={draft.fallback_provider_ids ?? []}
            providerId={draft.provider_id}
            instructions={draft.instructions}
            providers={providers}
            onParamsChange={(params) => update({ params })}
            onFallbacksChange={(fallback_provider_ids) => update({ fallback_provider_ids })}
          />

          <section className="form-section" aria-labelledby={`${id}-skills`}>
            <h3 className="form-section__title" id={`${id}-skills`}>
              Default skills
            </h3>
            {skills.length === 0 ? (
              <p className="field__hint">
                No skills installed yet. <a href={routeHref.skills}>Add skills from ECC</a> and they
                show up here.
              </p>
            ) : (
              <div className="check-list">
                {skills.map((skill) => (
                  <label key={skill.id} className="check">
                    <input
                      type="checkbox"
                      checked={draft.skills.includes(skill.id)}
                      onChange={() => update({ skills: toggle(draft.skills, skill.id) })}
                    />
                    <span className="check__label">
                      <Sparkles size={13} aria-hidden /> {skill.name}
                    </span>
                    <span dir="auto" className="check__hint">{skill.description}</span>
                  </label>
                ))}
              </div>
            )}
            <p className="field__hint">The agent sees these skills and loads one when it fits.</p>
          </section>

          {memoryTools.length > 0 && (
            <section className="form-section" aria-label="Memory tools">
              <h3 className="form-section__title">Memory tools</h3>
              <div className="check-list">
                {memoryTools.map((tool) => (
                  <label key={tool.name} className="check" data-disabled>
                    <input type="checkbox" checked disabled readOnly />
                    <span className="check__label">
                      <span className="mono">{tool.name}</span>
                      <span className="tag">every agent</span>
                    </span>
                    <span dir="auto" className="check__hint">{tool.description}</span>
                  </label>
                ))}
              </div>
              <p className="field__hint">
                Every agent can look things up and record what later tasks should know. After a
                task, AgentForge also suggests memories. Review them on the{" "}
                <a href="#/memory">Memory page</a>.
              </p>
            </section>
          )}

          {groups.map((group) => (
            <section key={group.label} className="form-section" aria-label={group.label}>
              <h3 dir="auto" className="form-section__title">{group.label}</h3>
              <div className="check-list">
                {group.items.map((tool) => {
                  const isLocked = isReadOnly && tool.requires_approval;
                  return (
                    <label key={tool.name} className="check" data-disabled={isLocked}>
                      <input
                        type="checkbox"
                        checked={!isLocked && draft.tools.includes(tool.name)}
                        disabled={isLocked}
                        onChange={() => update({ tools: toggle(draft.tools, tool.name) })}
                      />
                      <span className="check__label">
                        <span className="mono">{tool.name}</span>
                        {tool.requires_approval && (
                          <span className="tag">
                            <Lock size={11} aria-hidden />
                            {isLocked ? "not for this role" : "needs approval"}
                          </span>
                        )}
                      </span>
                      <span dir="auto" className="check__hint">{tool.description}</span>
                    </label>
                  );
                })}
              </div>
            </section>
          ))}
        </>
      )}
    </Drawer>
  );
}
