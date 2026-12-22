import { useState } from "react";
import { api, errorMessage } from "../api/client";
import type { Agent, AskLevel, ModelTier, Project } from "../api/types";
import { useResource } from "../hooks/useResource";
import { TIERS } from "../lib/tiers";

/** Who leads the tasks of the current project. Shown to its owner. */
export function ProductOwnerPanel() {
  const projects = useResource(api.projects);
  const agents = useResource(api.listAgents);
  const current = Array.isArray(projects.data)
    ? projects.data.find((project) => project.current)
    : undefined;
  if (current?.role !== "owner" || !Array.isArray(agents.data)) return null;
  return (
    <ProductOwnerForm
      key={current.id}
      project={current}
      agents={agents.data}
      onSaved={projects.reload}
    />
  );
}

function ProductOwnerForm({
  project,
  agents,
  onSaved,
}: {
  project: Project;
  agents: Agent[];
  onSaved: () => unknown;
}) {
  const [agentId, setAgentId] = useState(project.product_owner_agent_id ?? "");
  const [instructions, setInstructions] = useState(project.po_instructions ?? "");
  const [tier, setTier] = useState<ModelTier>(project.po_model_tier ?? "default");
  const [ask, setAsk] = useState<AskLevel>(project.po_ask_level ?? "ask_when_unclear");
  const [status, setStatus] = useState<"idle" | "saving" | "saved">("idle");
  const [error, setError] = useState<string | null>(null);

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setStatus("saving");
    try {
      await api.setProductOwner(project.id, {
        product_owner_agent_id: agentId || null,
        po_instructions: instructions,
        po_model_tier: tier,
        po_ask_level: ask,
      });
      setStatus("saved");
      await onSaved();
    } catch (err) {
      setStatus("idle");
      setError(errorMessage(err));
    }
  };

  return (
    <section className="split" aria-labelledby="po-title">
      <div className="split__intro">
        <h2 className="panel__title" id="po-title">
          Product owner
        </h2>
        <p className="field__hint">
          One agent that plans and accepts every task in {project.name}. Add it from the Product
          owner template under Agents &amp; workflows.
        </p>
      </div>
      <form className="split__body panel stack" onSubmit={(event) => void save(event)}>
        <label className="field">
          <span className="field__label">Agent</span>
          <select
            className="input"
            value={agentId}
            onChange={(event) => setAgentId(event.target.value)}
          >
            <option value="">None</option>
            {agents.map((agent) => (
              <option key={agent.id} value={agent.id}>
                {agent.name}
              </option>
            ))}
          </select>
        </label>
        {agentId && (
          <>
            <label className="field">
              <span className="field__label">Model</span>
              <select
                className="input"
                value={tier}
                onChange={(event) => setTier(event.target.value as ModelTier)}
              >
                <option value="default">The agent’s own</option>
                {TIERS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span className="field__label">Before acting</span>
              <select
                className="input"
                value={ask}
                onChange={(event) => setAsk(event.target.value as AskLevel)}
              >
                <option value="ask_first">Ask before every change</option>
                <option value="ask_when_unclear">Raise questions when the request is unclear</option>
                <option value="autonomous">Decide and record assumptions</option>
              </select>
              <span className="field__hint">This never loosens a task’s approval settings.</span>
            </label>
            <label className="field">
              <span className="field__label">Project instructions</span>
              <textarea
                className="input"
                rows={4}
                maxLength={4000}
                value={instructions}
                onChange={(event) => setInstructions(event.target.value)}
              />
            </label>
          </>
        )}
        {error && (
          <p className="field__error" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions">
          <button className="btn btn--primary" type="submit" disabled={status === "saving"}>
            {status === "saving" ? "Saving…" : "Save product owner"}
          </button>
          <span role="status" className="field__hint">
            {status === "saved" ? "Saved." : ""}
          </span>
        </div>
      </form>
    </section>
  );
}
