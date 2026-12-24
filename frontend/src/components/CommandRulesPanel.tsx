import { useState } from "react";
import { Trash2 } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { CommandRule, Project } from "../api/types";
import { useResource } from "../hooks/useResource";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";
import { Select } from "./ui/Select";

const NEW_RULE: CommandRule = { effect: "deny", pattern: "", directory: "", network: false };

function describe(rule: CommandRule): string {
  const parts = [rule.directory && `in ${rule.directory}`, rule.network && "uses the network"];
  return parts.filter(Boolean).join(" · ");
}

/** Which shell commands the current project forbids or allows. Shown to its owner. */
export function CommandRulesPanel() {
  const projects = useResource(api.projects);
  const current = Array.isArray(projects.data)
    ? projects.data.find((project) => project.current)
    : undefined;
  if (current?.role !== "owner") return null;
  return <CommandRulesForm key={current.id} project={current} onSaved={projects.reload} />;
}

export function CommandRulesForm({
  project,
  onSaved,
}: {
  project: Project;
  onSaved: () => unknown;
}) {
  const [rules, setRules] = useState<CommandRule[]>(project.command_rules ?? []);
  const [draft, setDraft] = useState<CommandRule>(NEW_RULE);
  const [isSaving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async (next: CommandRule[]): Promise<boolean> => {
    setError(null);
    setSaving(true);
    try {
      await api.setCommandRules(project.id, next);
      setRules(next);
      toast("Command rules saved");
      await onSaved();
      return true;
    } catch (err) {
      setError(errorMessage(err));
      return false;
    } finally {
      setSaving(false);
    }
  };

  const remove = async (index: number) => {
    const rule = rules[index];
    // Dropping a deny rule lets agents run what it refused, so it asks first.
    if (rule.effect === "deny") {
      const confirmed = await confirmAction({
        message: `Remove the deny rule “${rule.pattern}”? Agents may then be able to run these commands.`,
        confirmLabel: "Remove rule",
        tone: "danger",
      });
      if (!confirmed) return;
    }
    await save(rules.filter((_, other) => other !== index));
  };

  const add = async (event: React.FormEvent) => {
    event.preventDefault();
    const rule = { ...draft, pattern: draft.pattern.trim(), directory: draft.directory.trim() };
    if (!rule.pattern) {
      setError("Enter a command pattern.");
      return;
    }
    if (await save([...rules, rule])) setDraft(NEW_RULE);
  };

  return (
    <section className="split" aria-labelledby="rules-title">
      <div className="split__intro">
        <h3 className="panel__title" id="rules-title">
          Command rules
        </h3>
        <p className="field__hint">
          Deny refuses a command in every mode and always wins. Allow skips the question only for
          commands on Auto that AgentForge can read completely. In patterns, * stands for any text.
          Rules read the command line and are not a sandbox, so network rules are a best guess.
        </p>
      </div>
      <div className="split__body panel stack">
        {rules.length === 0 ? (
          <p className="field__hint">No rules yet. Approval settings apply as usual.</p>
        ) : (
          <ul className="rules">
            {rules.map((rule, index) => (
              <li key={index} className="rules__item">
                <span className="rules__effect" data-effect={rule.effect}>
                  {rule.effect === "deny" ? "Deny" : "Allow"}
                </span>
                <code className="mono rules__pattern">{rule.pattern}</code>
                <span className="field__hint">{describe(rule)}</span>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={`Remove ${rule.effect} rule ${rule.pattern}`}
                  disabled={isSaving}
                  onClick={() => void remove(index)}
                >
                  <Trash2 size={14} aria-hidden />
                </button>
              </li>
            ))}
          </ul>
        )}
        <form className="stack" onSubmit={(event) => void add(event)}>
          <div className="field">
            <label className="field__label" htmlFor="rule-effect">
              Rule
            </label>
            <Select
              id="rule-effect"
              value={draft.effect}
              options={[
                { value: "deny", label: "Deny" },
                { value: "allow", label: "Allow" },
              ]}
              onChange={(effect) => setDraft({ ...draft, effect: effect as CommandRule["effect"] })}
            />
          </div>
          <label className="field">
            <span className="field__label">Command pattern</span>
            <input
              className="input mono"
              value={draft.pattern}
              maxLength={200}
              placeholder="npm install*"
              onChange={(event) => setDraft({ ...draft, pattern: event.target.value })}
            />
          </label>
          <label className="field">
            <span className="field__label">Folder pattern (optional)</span>
            <input
              className="input mono"
              value={draft.directory}
              maxLength={300}
              placeholder="*/my-project/web"
              onChange={(event) => setDraft({ ...draft, directory: event.target.value })}
            />
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={draft.network}
              onChange={(event) => setDraft({ ...draft, network: event.target.checked })}
            />
            <span className="check__label">Only commands that look like they use the network</span>
          </label>
          {error && (
            <p className="field__error" role="alert">
              {error}
            </p>
          )}
          <div className="form-actions">
            <button className="btn btn--primary" type="submit" disabled={isSaving}>
              {isSaving ? "Saving…" : "Add rule"}
            </button>
          </div>
        </form>
      </div>
    </section>
  );
}
