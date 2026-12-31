import { lazy, Suspense, useState } from "react";
import { Bot, Copy, Download, GitFork, Package, Plus, Sparkles, Star, Trash2, XCircle } from "lucide-react";
import { api, errorMessage } from "../api/client";
import { LoadError, LoadingState } from "../components/States";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";
import type { Agent, AgentInput, Provider, Workflow } from "../api/types";
import { AgentEditor } from "../components/AgentEditor";
import { EvalsDrawer } from "../components/EvalsDrawer";
import { ExportDialog, type ExportChoice } from "../components/ExportDialog";
import { AgentPackages } from "../components/AgentPackages";
import { AgentTemplates } from "../components/AgentTemplates";
import { useResource, type Resource } from "../hooks/useResource";
import { tabProps } from "../components/ui/tabs";
import { useKeptState } from "../lib/persist";
import { ROLE_LABEL } from "../lib/plan";
import { NO_REQUIREMENTS } from "../lib/requirements";
import { modelLabel } from "../lib/format";

const BLANK: AgentInput = {
  name: "",
  role: "executor",
  provider_id: null,
  instructions: "",
  tools: [
    "list_directory",
    "read_file",
    "find_files",
    "search_files",
    "write_file",
    "edit_file",
    "run_command",
  ],
  max_steps: 25,
  description: "",
  skills: [],
  requirements: NO_REQUIREMENTS,
};

// The graph editor (React Flow) loads only when this page opens.
const WorkflowEditor = lazy(() =>
  import("../components/WorkflowEditor").then((m) => ({ default: m.WorkflowEditor })),
);

type Tab = "workflows" | "agents" | "packages";
type Props = { providers: Resource<Provider[]> };

export function AgentsView({ providers }: Props) {
  const agents = useResource(api.listAgents);
  const workflows = useResource(api.listWorkflows);
  const tools = useResource(api.listTools);
  const skills = useResource(api.listSkills);
  const templates = useResource(api.agentTemplates);
  const [tab, setTab] = useKeptState<Tab>("agents.tab", "workflows");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [isCreating, setCreating] = useState(false);
  const [testing, setTesting] = useState<Agent | null>(null);
  const [exporting, setExporting] = useState<ExportChoice | null>(null);
  const [editing, setEditing] = useState<Agent | AgentInput | null>(null);
  const [error, setError] = useState<string | null>(null);
  const providerList = providers.data ?? [];
  const agentList = agents.data ?? [];
  const flowList = workflows.data ?? [];
  const current: Workflow | null = isCreating
    ? null
    : (flowList.find((w) => w.id === selectedId) ??
      flowList.find((w) => w.is_default) ??
      flowList[0] ??
      null);

  const modelOf = (agent: Agent) => {
    const provider = providerList.find((p) => p.id === agent.provider_id);
    return provider ? modelLabel(provider.name, provider.model) : "Task's model";
  };
  const usedIn = (agent: Agent) =>
    flowList.filter((w) => w.nodes.some((n) => n.agent_id === agent.id)).map((w) => w.name);

  const saveAgent = async (input: AgentInput) => {
    if (editing && "id" in editing) await api.updateAgent(editing.id, input);
    else await api.createAgent(input);
    setEditing(null);
    await agents.reload();
  };

  const deleteAgent = async (agent: Agent) => {
    const confirmed = await confirmAction({
      message: `Delete the agent “${agent.name}”?`,
      confirmLabel: "Delete agent",
      tone: "danger",
    });
    if (!confirmed) return;
    setError(null);
    try {
      await api.deleteAgent(agent.id);
      toast("Agent deleted");
      await agents.reload();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const duplicate = async (copy: () => Promise<unknown>, reload: () => unknown) => {
    setError(null);
    try {
      await copy();
      toast("Copy made");
      await reload();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const tabs: { value: Tab; label: string; count?: number; Icon: typeof Bot }[] = [
    { value: "workflows", label: "Workflows", count: workflows.data?.length, Icon: GitFork },
    { value: "agents", label: "Agents", count: agents.data?.length, Icon: Bot },
    { value: "packages", label: "Packages", Icon: Package },
  ];

  return (
    <div className="page page--wide">
      <header className="page__header">
        <div>
          <h1 className="page__title">Agents & workflows</h1>
          <p className="page__lede">
            Agents are your team. Workflows decide who works on which part, and who hands off to
            whom.
          </p>
        </div>
        {tab === "packages" ? null : tab === "agents" ? (
          <button type="button" className="btn btn--primary" onClick={() => setEditing({ ...BLANK })}>
            <Plus size={16} aria-hidden /> New agent
          </button>
        ) : (
          <button
            type="button"
            className="btn btn--primary"
            onClick={() => setCreating(true)}
            disabled={agentList.length === 0}
          >
            <Plus size={16} aria-hidden /> New workflow
          </button>
        )}
      </header>

      <div className="tabs" role="tablist" aria-label="Agents and workflows">
        {tabs.map(({ value, label, count, Icon }) => (
          <button
            key={value}
            className="tabs__tab"
            {...tabProps(tabs.map((t) => t.value), value, tab, setTab)}
          >
            <Icon size={15} aria-hidden /> {label}{" "}
            {count !== undefined && <span className="count">{count}</span>}
          </button>
        ))}
      </div>

      {error && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> {error}
        </div>
      )}

      {tab === "workflows" && (
        <div
          role="tabpanel"
          id="panel-workflows"
          aria-labelledby="tab-workflows"
          className="wf-layout"
        >
          <nav className="wf-list" aria-label="Workflows">
            {workflows.loading && !workflows.data && <LoadingState label="Loading workflows…" rows={2} />}
            {workflows.error && !workflows.data && (
              <LoadError message={workflows.error} onRetry={workflows.reload} />
            )}
            {flowList.map((flow) => (
              <button
                key={flow.id}
                type="button"
                className="wf-list__item"
                aria-current={!isCreating && current?.id === flow.id ? "true" : undefined}
                onClick={() => {
                  setCreating(false);
                  setSelectedId(flow.id);
                }}
              >
                <span className="wf-list__name">
                  {flow.name}
                  {flow.is_default && (
                    <span className="tag tag--accent">
                      <Star size={11} aria-hidden /> Default
                    </span>
                  )}
                </span>
                <span className="wf-list__meta">
                  {flow.nodes.length} {flow.nodes.length === 1 ? "step" : "steps"}
                  {flow.delegation ? " · delegation on" : ""}
                </span>
              </button>
            ))}
            {isCreating && (
              <span className="wf-list__item" aria-current="true">
                <span className="wf-list__name">New workflow</span>
                <span className="wf-list__meta">Not saved yet</span>
              </span>
            )}
          </nav>
          {agents.error && !agents.data && workflows.data ? (
            <LoadError message={agents.error} onRetry={agents.reload} />
          ) : agents.data && (isCreating || current) ? (
            <Suspense fallback={<p className="working">Loading the workflow studio…</p>}>
            <WorkflowEditor
              key={isCreating ? "new" : current?.id}
              workflow={current}
              agents={agentList}
              providers={providerList}
              actions={
                !isCreating &&
                current && (
                  <>
                    <button
                      type="button"
                      className="btn btn--ghost"
                      onClick={() =>
                        setExporting({ title: current.name, workflowIds: [current.id] })
                      }
                    >
                      <Download size={15} aria-hidden /> Export workflow
                    </button>
                    <button
                      type="button"
                      className="btn btn--ghost"
                      onClick={() =>
                        void duplicate(async () => {
                          const copy = await api.duplicateWorkflow(current.id);
                          setSelectedId(copy.id);
                        }, workflows.reload)
                      }
                    >
                      <Copy size={15} aria-hidden /> Duplicate
                    </button>
                  </>
                )
              }
              onSaved={(saved) => {
                setCreating(false);
                setSelectedId(saved.id);
                void workflows.reload();
              }}
              onDeleted={() => {
                setSelectedId(null);
                void workflows.reload();
              }}
            />
            </Suspense>
          ) : (
            workflows.data?.length === 0 && (
              <div className="empty">
                <h2 className="empty__title">No workflows yet</h2>
                <p>Create one to decide which agents work on a team task, and in what order.</p>
              </div>
            )
          )}
        </div>
      )}

      {tab === "agents" && (
        <div role="tabpanel" id="panel-agents" aria-labelledby="tab-agents">
          {agents.loading && !agents.data && <LoadingState label="Loading agents…" />}
          {agents.error && !agents.data && (
            <LoadError message={agents.error} onRetry={agents.reload} />
          )}
          {agents.data?.length === 0 && (
            <div className="empty">
              <h2 className="empty__title">No agents yet</h2>
              <p>Create one, or add a template below.</p>
            </div>
          )}
          <ul className="agent-grid">
            {agentList.map((agent) => {
              const flows = usedIn(agent);
              return (
                <li key={agent.id} className="agent-tile" data-role={agent.role}>
                  <div className="agent-tile__head">
                    <span dir="auto" className="agent-badge" data-agent={agent.role}>
                      {ROLE_LABEL[agent.role]}
                    </span>
                    <h2 dir="auto" className="agent-tile__name">{agent.name}</h2>
                  </div>
                  <p dir="auto" className="agent-tile__desc">
                    {agent.description || agent.instructions || "No description."}
                  </p>
                  <div className="agent-tile__facts">
                    <span className="tag">
                      <Bot size={11} aria-hidden /> {modelOf(agent)}
                    </span>
                    <span className="tag">{agent.tools.length} {agent.tools.length === 1 ? "tool" : "tools"}</span>
                    <span className="tag">max {agent.max_steps} turns</span>
                    {agent.skills.length > 0 && (
                      <span className="tag tag--accent">
                        <Sparkles size={11} aria-hidden /> {agent.skills.length}{" "}
                        {agent.skills.length === 1 ? "skill" : "skills"}
                      </span>
                    )}
                  </div>
                  <p className="agent-tile__used">
                    {flows.length ? `In ${flows.join(", ")}` : "Not in any workflow"}
                  </p>
                  <div className="agent-tile__actions">
                    <button
                      type="button"
                      className="btn"
                      onClick={() => setEditing(agent)}
                      aria-label={`Edit ${agent.name}`}
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      className="btn"
                      onClick={() => setTesting(agent)}
                      aria-label={`Tests for ${agent.name}`}
                    >
                      Tests
                    </button>
                    <span className="agent-tile__more">
                      <button
                        type="button"
                        className="icon-btn"
                        aria-label={`Export ${agent.name}`}
                        title="Export"
                        onClick={() => setExporting({ title: agent.name, agentIds: [agent.id] })}
                      >
                        <Download size={16} aria-hidden />
                      </button>
                      <button
                        type="button"
                        className="icon-btn"
                        aria-label={`Duplicate ${agent.name}`}
                        title="Duplicate"
                        onClick={() =>
                          void duplicate(() => api.duplicateAgent(agent.id), agents.reload)
                        }
                      >
                        <Copy size={16} aria-hidden />
                      </button>
                      <button
                        type="button"
                        className="icon-btn"
                        aria-label={`Delete ${agent.name}`}
                        title="Delete"
                        onClick={() => void deleteAgent(agent)}
                      >
                        <Trash2 size={16} aria-hidden />
                      </button>
                    </span>
                  </div>
                </li>
              );
            })}
          </ul>
          {templates.data && templates.data.length > 0 && (
            <AgentTemplates templates={templates.data} onAdded={() => agents.reload()} />
          )}
        </div>
      )}

      {tab === "packages" && (
        <div role="tabpanel" id="panel-packages" aria-labelledby="tab-packages">
          <AgentPackages
            agents={agentList}
            workflows={flowList}
            providers={providerList}
            onChanged={() => {
              void agents.reload();
              void workflows.reload();
              void skills.reload();
            }}
          />
        </div>
      )}

      <EvalsDrawer agent={testing} providers={providerList} onClose={() => setTesting(null)} />

      <ExportDialog choice={exporting} onClose={() => setExporting(null)} />

      <AgentEditor
        agent={editing}
        providers={providerList}
        tools={tools.data ?? []}
        skills={skills.data ?? []}
        onSave={saveAgent}
        onClose={() => setEditing(null)}
      />
    </div>
  );
}
