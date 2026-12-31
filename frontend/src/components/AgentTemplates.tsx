import { useState } from "react";
import { CheckCircle2, Eye, Plus, Sparkles, XCircle } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { AddedTemplate, AgentTemplate } from "../api/types";
import { ROLE_LABEL } from "../lib/plan";

type Props = {
  templates: AgentTemplate[];
  /** Called after an agent was created, so the list can reload. */
  onAdded: (added: AddedTemplate) => void | Promise<void>;
};

/** What happened, in one sentence, including skills the user still has to install. */
export function addedMessage({ agent, attached_skills, missing_skills }: AddedTemplate): string {
  const parts = [`Added ${agent.name}.`];
  if (attached_skills.length) parts.push(`Attached skills: ${attached_skills.join(", ")}.`);
  if (missing_skills.length) {
    parts.push(`Not installed yet: ${missing_skills.join(", ")}. Install them on the Skills page.`);
  }
  return parts.join(" ");
}

export function AgentTemplates({ templates, onAdded }: Props) {
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const add = async (template: AgentTemplate) => {
    setBusyKey(template.key);
    setMessage(null);
    try {
      const added = await api.addAgentTemplate(template.key);
      setMessage({ ok: true, text: addedMessage(added) });
      await onAdded(added);
    } catch (err) {
      setMessage({ ok: false, text: errorMessage(err) });
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <section className="templates" aria-labelledby="templates-title">
      <div className="templates__head">
        <h2 id="templates-title" className="templates__title">
          Start from a template
        </h2>
        <p className="templates__lede">
          Ready-made roles you can edit after adding. Writes and commands still need your approval.
        </p>
      </div>
      <div role="status" aria-live="polite">
        {message && (
          <p className={`notice ${message.ok ? "notice--ok" : "notice--error"}`}>
            {message.ok ? <CheckCircle2 size={16} aria-hidden /> : <XCircle size={16} aria-hidden />}
            {message.text}
          </p>
        )}
      </div>
      <ul className="templates__list">
        {templates.map((template) => (
          <li key={template.key} className="template">
            <div className="template__text">
              <h3 className="template__name">
                {template.name}
                <span dir="auto" className="agent-badge" data-agent={template.role}>
                  {ROLE_LABEL[template.role]}
                </span>
                {template.read_only && (
                  <span className="tag">
                    <Eye size={11} aria-hidden /> Read-only
                  </span>
                )}
              </h3>
              <p dir="auto" className="template__desc">{template.description}</p>
              <p className="template__meta">
                {template.tools.length} tools · max {template.max_steps} turns
                {template.suggested_skills.length > 0 && (
                  <span className="template__skills">
                    <Sparkles size={11} aria-hidden /> {template.suggested_skills.join(", ")}
                  </span>
                )}
              </p>
            </div>
            <button
              type="button"
              className="btn"
              onClick={() => void add(template)}
              disabled={busyKey !== null}
              aria-label={`Add ${template.name}`}
            >
              <Plus size={15} aria-hidden /> {busyKey === template.key ? "Adding…" : "Add"}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
