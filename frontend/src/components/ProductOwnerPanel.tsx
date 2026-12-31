import { useId, useState } from "react";
import { api, errorMessage } from "../api/client";
import type { Agent, AskLevel, ModelTier, Project } from "../api/types";
import { routeHref } from "../hooks/useHashRoute";
import { useResource } from "../hooks/useResource";
import { TIERS } from "../lib/tiers";
import { CharCount } from "./ui/CharCount";
import { SaveRow, type SaveStatus } from "./ui/SaveRow";
import { Select } from "./ui/Select";

const ASK_LEVELS: { value: AskLevel; label: string }[] = [
  { value: "ask_first", label: "Ask before every change" },
  { value: "ask_when_unclear", label: "Raise questions when the request is unclear" },
  { value: "autonomous", label: "Decide and record assumptions" },
];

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
  const id = useId();
  const [agentId, setAgentId] = useState(project.product_owner_agent_id ?? "");
  const [instructions, setInstructions] = useState(project.po_instructions ?? "");
  const [tier, setTier] = useState<ModelTier>(project.po_model_tier ?? "default");
  const [ask, setAsk] = useState<AskLevel>(project.po_ask_level ?? "ask_when_unclear");
  const [status, setStatus] = useState<SaveStatus>("idle");
  const [error, setError] = useState<string | null>(null);

  const isDirty =
    agentId !== (project.product_owner_agent_id ?? "") ||
    instructions !== (project.po_instructions ?? "") ||
    tier !== (project.po_model_tier ?? "default") ||
    ask !== (project.po_ask_level ?? "ask_when_unclear");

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
        <h3 className="panel__title" id="po-title">
          Product owner
        </h3>
        <p className="field__hint">
          One agent that plans and accepts every task in {project.name}. Add it from the Product
          owner template under Agents &amp; workflows.
        </p>
      </div>
      <form className="split__body panel stack" onSubmit={(event) => void save(event)}>
        <div className="field">
          <label className="field__label" htmlFor={`${id}-agent`}>
            Agent
          </label>
          <Select
            id={`${id}-agent`}
            value={agentId}
            placeholder="None"
            options={[
              { value: "", label: "None" },
              ...agents.map((agent) => ({ value: agent.id, label: agent.name })),
            ]}
            onChange={(next) => {
              setAgentId(next);
              setStatus("idle");
            }}
          />
          {agents.length === 0 && (
            <span className="field__hint">
              <a href={routeHref.agents}>Add an agent</a> first.
            </span>
          )}
        </div>
        {agentId && (
          <>
            <div className="field">
              <label className="field__label" htmlFor={`${id}-model`}>
                Model
              </label>
              <Select
                id={`${id}-model`}
                value={tier}
                options={[{ value: "default", label: "The agent’s own" }, ...TIERS]}
                onChange={(next) => {
                  setTier(next as ModelTier);
                  setStatus("idle");
                }}
              />
            </div>
            <div className="field">
              <label className="field__label" htmlFor={`${id}-ask`}>
                Before acting
              </label>
              <Select
                id={`${id}-ask`}
                value={ask}
                options={ASK_LEVELS}
                aria-describedby={`${id}-ask-hint`}
                onChange={(next) => {
                  setAsk(next as AskLevel);
                  setStatus("idle");
                }}
              />
              <span className="field__hint" id={`${id}-ask-hint`}>
                This never loosens a task’s approval settings.
              </span>
            </div>
            <div className="field">
              <label className="field__label" htmlFor={`${id}-instructions`}>
                Project instructions
              </label>
              <textarea dir="auto"
                id={`${id}-instructions`}
                className="textarea textarea--short"
                rows={4}
                maxLength={4000}
                value={instructions}
                onChange={(event) => {
                  setInstructions(event.target.value);
                  setStatus("idle");
                }}
              />
              <CharCount length={instructions.length} max={4000} />
            </div>
          </>
        )}
        {error && (
          <p className="field__error" role="alert">
            {error}
          </p>
        )}
        <SaveRow status={status} isDirty={isDirty} label="Save product owner" />
      </form>
    </section>
  );
}
