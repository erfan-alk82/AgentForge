import { useState } from "react";
import { ArrowRight, Bot, Pencil, Plus, Trash2, XCircle } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Agent, AgentInput, AgentRole, Provider, Team } from "../api/types";
import { AgentEditor } from "../components/AgentEditor";
import { useResource, type Resource } from "../hooks/useResource";
import { ROLE_LABEL } from "../lib/plan";

const ROLES: AgentRole[] = ["planner", "executor", "reviewer"];
const BLANK: AgentInput = {
  name: "",
  role: "executor",
  provider_id: null,
  instructions: "",
  tools: ["list_directory", "read_file", "search_files", "write_file", "edit_file", "run_command"],
  max_steps: 25,
};

type Props = { providers: Resource<Provider[]> };

export function AgentsView({ providers }: Props) {
  const agents = useResource(api.listAgents);
  const team = useResource(api.getTeam);
  const tools = useResource(api.listTools);
  const [editing, setEditing] = useState<Agent | AgentInput | null>(null);
  const [error, setError] = useState<string | null>(null);
  const providerList = providers.data ?? [];
  const list = agents.data ?? [];

  const modelOf = (agent: Agent | undefined) => {
    const provider = providerList.find((p) => p.id === agent?.provider_id);
    return provider ? `${provider.name} · ${provider.model}` : "Task's model";
  };

  const act = async (action: () => Promise<unknown>) => {
    setError(null);
    try {
      await action();
      await Promise.all([agents.reload(), team.reload()]);
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const save = async (input: AgentInput) => {
    if (editing && "id" in editing) await api.updateAgent(editing.id, input);
    else await api.createAgent(input);
    setEditing(null);
    await Promise.all([agents.reload(), team.reload()]);
  };

  return (
    <div className="page">
      <header className="page__header">
        <div>
          <h1 className="page__title">Agents</h1>
          <p className="page__lede">
            Who does the work. Team tasks run planner → executor → reviewer, and each agent can use
            its own model.
          </p>
        </div>
        <button type="button" className="btn btn--primary" onClick={() => setEditing({ ...BLANK })}>
          <Plus size={16} aria-hidden /> New agent
        </button>
      </header>

      {error && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> {error}
        </div>
      )}

      <section aria-labelledby="team-title">
        <h2 className="section-title" id="team-title">
          Team
        </h2>
        <ol className="team-flow">
          {ROLES.map((role, index) => {
            const options = list.filter((a) => a.role === role);
            const chosen = list.find((a) => a.id === team.data?.[role]);
            return (
              <li key={role} className="team-flow__slot">
                <div className="team-card" data-agent={role}>
                  <span className="agent-badge" data-agent={role}>
                    {ROLE_LABEL[role]}
                  </span>
                  <label className="visually-hidden" htmlFor={`team-${role}`}>
                    {ROLE_LABEL[role]} agent
                  </label>
                  <select
                    id={`team-${role}`}
                    className="select"
                    value={chosen?.id ?? ""}
                    onChange={(e) =>
                      void act(() => api.setTeam({ [role]: e.target.value } as Team))
                    }
                  >
                    {options.length === 0 && <option value="">No {role} agents</option>}
                    {options.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.name}
                      </option>
                    ))}
                  </select>
                  <span className="team-card__model">
                    <Bot size={13} aria-hidden /> {modelOf(chosen)}
                  </span>
                </div>
                {index < ROLES.length - 1 && (
                  <ArrowRight className="team-flow__arrow" size={18} aria-hidden />
                )}
              </li>
            );
          })}
        </ol>
      </section>

      <section aria-labelledby="library-title">
        <h2 className="section-title" id="library-title">
          All agents
        </h2>
        {agents.loading && !agents.data && <p className="working">Loading agents…</p>}
        {agents.error && !agents.data && (
          <div className="notice notice--error" role="alert">
            <XCircle size={16} aria-hidden /> {agents.error}
          </div>
        )}
        <ul className="provider-list">
          {list.map((agent) => (
            <li key={agent.id} className="provider-row">
              <div>
                <div className="provider-row__name">
                  <span className="agent-badge" data-agent={agent.role}>
                    {ROLE_LABEL[agent.role]}
                  </span>
                  {agent.name}
                </div>
                <div className="provider-row__meta">
                  <span>{modelOf(agent)}</span>
                  <span>{agent.tools.length} tools</span>
                  <span>max {agent.max_steps} turns</span>
                  {agent.instructions && (
                    <span className="agent-row__instructions">“{agent.instructions}”</span>
                  )}
                </div>
              </div>
              <div className="provider-row__actions">
                <button
                  type="button"
                  className="icon-btn"
                  onClick={() => setEditing(agent)}
                  aria-label={`Edit ${agent.name}`}
                >
                  <Pencil size={16} aria-hidden />
                </button>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={`Delete ${agent.name}`}
                  onClick={() => {
                    if (window.confirm(`Delete the agent “${agent.name}”?`)) {
                      void act(() => api.deleteAgent(agent.id));
                    }
                  }}
                >
                  <Trash2 size={16} aria-hidden />
                </button>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <AgentEditor
        agent={editing}
        providers={providerList}
        tools={tools.data ?? []}
        onSave={save}
        onClose={() => setEditing(null)}
      />
    </div>
  );
}
