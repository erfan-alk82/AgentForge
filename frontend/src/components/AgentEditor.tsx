import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";
import { Lock, X } from "lucide-react";
import { errorMessage } from "../api/client";
import type { Agent, AgentInput, AgentRole, Provider, ToolInfo } from "../api/types";

type Props = {
  /** The agent to edit, a blank draft for a new one, or null when closed. */
  agent: Agent | AgentInput | null;
  providers: readonly Provider[];
  tools: readonly ToolInfo[];
  onSave: (input: AgentInput) => Promise<void>;
  onClose: () => void;
};

const ROLES: { value: AgentRole; label: string; hint: string }[] = [
  { value: "planner", label: "Planner", hint: "Breaks the task into steps. Always read-only." },
  { value: "executor", label: "Executor", hint: "Does the work. Changes still need your approval." },
  { value: "reviewer", label: "Reviewer", hint: "Checks the result. Always read-only." },
];

const READ_ONLY_ROLES = new Set<AgentRole>(["planner", "reviewer"]);

export function AgentEditor({ agent, providers, tools, onSave, onClose }: Props) {
  const id = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [draft, setDraft] = useState<AgentInput | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setSaving] = useState(false);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (agent) {
      setDraft({
        name: agent.name,
        role: agent.role,
        provider_id: agent.provider_id,
        instructions: agent.instructions,
        tools: agent.tools,
        max_steps: agent.max_steps,
      });
      setError(null);
      if (!dialog.open) {
        if (typeof dialog.showModal === "function") dialog.showModal();
        else dialog.setAttribute("open", "");
      }
    } else if (dialog.open) {
      if (typeof dialog.close === "function") dialog.close();
      else dialog.removeAttribute("open");
    }
  }, [agent]);

  const update = (patch: Partial<AgentInput>) => setDraft((d) => (d ? { ...d, ...patch } : d));
  const isReadOnly = draft ? READ_ONLY_ROLES.has(draft.role) : false;

  const toggleTool = (name: string) =>
    update({
      tools: draft?.tools.includes(name)
        ? draft.tools.filter((t) => t !== name)
        : [...(draft?.tools ?? []), name],
    });

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    event.stopPropagation();
    if (!draft) return;
    if (!draft.name.trim()) {
      setError("Give the agent a name.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await onSave({ ...draft, name: draft.name.trim() });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const groups = [
    { label: "Workspace", items: tools.filter((t) => !t.integration) },
    { label: "GitHub", items: tools.filter((t) => t.integration === "github") },
  ];
  const isExisting = agent !== null && "id" in agent;

  return createPortal(
    <dialog
      ref={dialogRef}
      className="dialog dialog--wide"
      aria-labelledby={`${id}-title`}
      onClose={onClose}
      onCancel={onClose}
    >
      {draft && (
        <form className="agent-form" onSubmit={submit} noValidate>
          <header className="dialog__head">
            <h2 className="dialog__title" id={`${id}-title`}>
              {isExisting ? `Edit ${draft.name || "agent"}` : "New agent"}
            </h2>
            <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
              <X size={18} aria-hidden />
            </button>
          </header>
          <div className="agent-form__body">
            {error && (
              <p className="field__error" role="alert">
                {error}
              </p>
            )}
            <div className="form-grid">
              <div className="field">
                <label className="field__label" htmlFor={`${id}-name`}>
                  Name
                </label>
                <input
                  id={`${id}-name`}
                  className="input"
                  value={draft.name}
                  maxLength={60}
                  onChange={(e) => update({ name: e.target.value })}
                />
              </div>
              <div className="field">
                <label className="field__label" htmlFor={`${id}-role`}>
                  Role
                </label>
                <select
                  id={`${id}-role`}
                  className="select"
                  value={draft.role}
                  onChange={(e) => update({ role: e.target.value as AgentRole })}
                  aria-describedby={`${id}-role-hint`}
                >
                  {ROLES.map((r) => (
                    <option key={r.value} value={r.value}>
                      {r.label}
                    </option>
                  ))}
                </select>
                <span className="field__hint" id={`${id}-role-hint`}>
                  {ROLES.find((r) => r.value === draft.role)?.hint}
                </span>
              </div>
              <div className="field">
                <label className="field__label" htmlFor={`${id}-provider`}>
                  Model
                </label>
                <select
                  id={`${id}-provider`}
                  className="select"
                  value={draft.provider_id ?? ""}
                  onChange={(e) => update({ provider_id: e.target.value || null })}
                >
                  <option value="">Use the task's model</option>
                  {providers.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} · {p.model}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label className="field__label" htmlFor={`${id}-steps`}>
                  Max model turns
                </label>
                <input
                  id={`${id}-steps`}
                  className="input"
                  type="number"
                  min={1}
                  max={100}
                  value={draft.max_steps}
                  onChange={(e) =>
                    update({ max_steps: Math.min(100, Math.max(1, Number(e.target.value) || 1)) })
                  }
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
              </div>
            </div>
            {groups.map((group) => (
              <fieldset key={group.label} className="toolset">
                <legend className="field__label">{group.label} tools</legend>
                {group.items.map((tool) => {
                  const isLocked = isReadOnly && tool.requires_approval;
                  return (
                    <label key={tool.name} className="toolset__item" data-disabled={isLocked}>
                      <input
                        type="checkbox"
                        checked={!isLocked && draft.tools.includes(tool.name)}
                        disabled={isLocked}
                        onChange={() => toggleTool(tool.name)}
                      />
                      <span className="mono">{tool.name}</span>
                      {tool.requires_approval && (
                        <span className="toolset__tag">
                          <Lock size={11} aria-hidden /> {isLocked ? "not for this role" : "approval"}
                        </span>
                      )}
                    </label>
                  );
                })}
              </fieldset>
            ))}
          </div>
          <footer className="dialog__foot">
            <button type="button" className="btn btn--ghost" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn--primary" disabled={isSaving}>
              {isSaving ? "Saving…" : "Save agent"}
            </button>
          </footer>
        </form>
      )}
    </dialog>,
    document.body,
  );
}
