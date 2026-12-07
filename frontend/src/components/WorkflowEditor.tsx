import { useEffect, useId, useState } from "react";
import { ArrowRight, LayoutGrid, Plus, Save, Star, Trash2, XCircle } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Agent, Provider, Workflow, WorkflowEdge, WorkflowInput, WorkflowNode } from "../api/types";
import { ROLE_LABEL } from "../lib/plan";
import {
  MAX_NODES,
  autoLayout,
  edgeProblem,
  nextNodeId,
  removeNode,
  runOrder,
} from "../lib/workflow";
import { Drawer } from "./Drawer";
import { Switch } from "./Switch";
import { WorkflowCanvas } from "./WorkflowCanvas";

type Props = {
  /** The saved workflow, or null for a new one. */
  workflow: Workflow | null;
  agents: readonly Agent[];
  providers: readonly Provider[];
  onSaved: (workflow: Workflow) => void;
  onDeleted: () => void;
};

function toInput(workflow: Workflow | null, agents: readonly Agent[]): WorkflowInput {
  if (workflow) {
    const { name, description, nodes, edges, delegation } = workflow;
    return { name, description, nodes, edges, delegation };
  }
  const first = agents.find((a) => a.role === "executor") ?? agents[0];
  const nodes = first ? [{ id: "step-1", agent_id: first.id, job: "", x: 24, y: 24 }] : [];
  return { name: "New workflow", description: "", nodes, edges: [], delegation: true };
}

export function WorkflowEditor({ workflow, agents, providers, onSaved, onDeleted }: Props) {
  const id = useId();
  const [draft, setDraft] = useState<WorkflowInput>(() => toInput(workflow, agents));
  const [selected, setSelected] = useState<string | null>(null);
  const [connectFrom, setConnectFrom] = useState<string | null>(null);
  const [addAgentId, setAddAgentId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [isSaving, setSaving] = useState(false);

  const saved = JSON.stringify(toInput(workflow, agents));
  const isDirty = workflow === null || JSON.stringify(draft) !== saved;
  const order = runOrder(draft.nodes, draft.edges) ?? draft.nodes.map((n) => n.id);
  const byId = new Map(draft.nodes.map((n) => [n.id, n]));
  const agentName = (node: WorkflowNode | undefined) =>
    agents.find((a) => a.id === node?.agent_id)?.name ?? "Missing agent";
  const editing = selected ? byId.get(selected) : undefined;

  useEffect(() => {
    if (!connectFrom) return;
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && setConnectFrom(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [connectFrom]);

  const update = (patch: Partial<WorkflowInput>) => setDraft((d) => ({ ...d, ...patch }));
  const updateNode = (nodeId: string, patch: Partial<WorkflowNode>) =>
    setDraft((d) => ({ ...d, nodes: d.nodes.map((n) => (n.id === nodeId ? { ...n, ...patch } : n)) }));

  const connect = (source: string, target: string) => {
    const problem = edgeProblem(draft.nodes, draft.edges, source, target);
    setConnectFrom(null);
    if (problem) {
      setNotice(problem);
      return;
    }
    setNotice(`${agentName(byId.get(source))} now hands off to ${agentName(byId.get(target))}.`);
    update({ edges: [...draft.edges, { source, target }] });
  };

  const onSelectNode = (nodeId: string) => {
    if (connectFrom) connect(connectFrom, nodeId);
    else setSelected(nodeId);
  };

  const toggleEdge = (source: string, target: string) => {
    const exists = draft.edges.some((e) => e.source === source && e.target === target);
    if (exists) {
      update({ edges: draft.edges.filter((e) => !(e.source === source && e.target === target)) });
    } else {
      connect(source, target);
    }
  };

  const addStep = () => {
    const agent = agents.find((a) => a.id === addAgentId) ?? agents[0];
    if (!agent || draft.nodes.length >= MAX_NODES) return;
    const newId = nextNodeId(draft.nodes);
    const last = order.at(-1);
    const right = Math.max(0, ...draft.nodes.map((n) => n.x));
    const node: WorkflowNode = { id: newId, agent_id: agent.id, job: "", x: right + 280, y: 24 };
    const edges: WorkflowEdge[] = last ? [...draft.edges, { source: last, target: newId }] : draft.edges;
    update({ nodes: [...draft.nodes, node], edges });
    setSelected(newId);
  };

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      const result = workflow
        ? await api.updateWorkflow(workflow.id, draft)
        : await api.createWorkflow(draft);
      setNotice("Workflow saved.");
      onSaved(result);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!workflow || !window.confirm(`Delete the workflow “${workflow.name}”?`)) return;
    try {
      await api.deleteWorkflow(workflow.id);
      onDeleted();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const makeDefault = async () => {
    if (!workflow) return;
    try {
      onSaved(await api.makeDefaultWorkflow(workflow.id));
      setNotice(`${workflow.name} is now the default for team tasks.`);
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <section className="wf-editor" aria-labelledby={`${id}-title`}>
      <h2 className="visually-hidden" id={`${id}-title`}>
        Edit workflow
      </h2>
      <div className="wf-editor__meta">
        <div className="field">
          <label className="field__label" htmlFor={`${id}-name`}>
            Workflow name
          </label>
          <input
            id={`${id}-name`}
            className="input wf-editor__name"
            value={draft.name}
            maxLength={80}
            onChange={(e) => update({ name: e.target.value })}
          />
        </div>
        <div className="field">
          <label className="field__label" htmlFor={`${id}-desc`}>
            When to use it <span className="field__hint">· optional</span>
          </label>
          <input
            id={`${id}-desc`}
            className="input"
            value={draft.description}
            maxLength={500}
            placeholder="e.g. Features that need docs and tests"
            onChange={(e) => update({ description: e.target.value })}
          />
        </div>
        <Switch
          isChecked={draft.delegation}
          onChange={(delegation) => update({ delegation })}
          label="Agents can delegate"
          description="An agent may hand a subtask to a teammate after it in the flow."
        />
      </div>

      <div className="wf-toolbar" role="toolbar" aria-label="Workflow tools">
        <label className="visually-hidden" htmlFor={`${id}-add`}>
          Agent for the new step
        </label>
        <select
          id={`${id}-add`}
          className="select wf-toolbar__select"
          value={addAgentId}
          onChange={(e) => setAddAgentId(e.target.value)}
        >
          <option value="">Choose an agent…</option>
          {agents.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name} · {ROLE_LABEL[a.role]}
            </option>
          ))}
        </select>
        <button
          type="button"
          className="btn"
          onClick={addStep}
          disabled={!addAgentId || draft.nodes.length >= MAX_NODES}
          title={draft.nodes.length >= MAX_NODES ? `At most ${MAX_NODES} steps` : undefined}
        >
          <Plus size={15} aria-hidden /> Add step
        </button>
        <button
          type="button"
          className="btn btn--ghost"
          onClick={() => update({ nodes: autoLayout(draft.nodes, draft.edges) })}
        >
          <LayoutGrid size={15} aria-hidden /> Arrange
        </button>
        <span className="wf-toolbar__spacer" />
        {workflow && !workflow.is_default && (
          <button type="button" className="btn btn--ghost" onClick={() => void makeDefault()}>
            <Star size={15} aria-hidden /> Make default
          </button>
        )}
        {workflow && (
          <button type="button" className="btn btn--ghost btn--danger" onClick={() => void remove()}>
            <Trash2 size={15} aria-hidden /> Delete
          </button>
        )}
        <button
          type="button"
          className="btn btn--primary"
          onClick={() => void save()}
          disabled={!isDirty || isSaving || draft.nodes.length === 0}
        >
          <Save size={15} aria-hidden /> {isSaving ? "Saving…" : isDirty ? "Save" : "Saved"}
        </button>
      </div>

      {error && (
        <div className="notice notice--error" role="alert">
          <XCircle size={16} aria-hidden /> {error}
        </div>
      )}
      <p className="wf-hint" role="status">
        {connectFrom
          ? `Choose the step that ${agentName(byId.get(connectFrom))} hands off to. Esc cancels.`
          : (notice ?? "Drag steps to arrange them. Click a step to describe its job; use the link button to connect it.")}
      </p>

      <WorkflowCanvas
        nodes={draft.nodes}
        edges={draft.edges}
        agents={agents}
        providers={providers}
        selectedId={selected}
        connectFrom={connectFrom}
        onSelect={onSelectNode}
        onMove={(nodeId, x, y) => updateNode(nodeId, { x: Math.round(x), y: Math.round(y) })}
        onStartConnect={(nodeId) => setConnectFrom((c) => (c === nodeId ? null : nodeId))}
        onRemoveEdge={(edge) => toggleEdge(edge.source, edge.target)}
        label={`${draft.name} workflow diagram`}
      />

      <section className="wf-order" aria-labelledby={`${id}-order`}>
        <h3 className="section-title" id={`${id}-order`}>
          What happens, in order
        </h3>
        <ol className="wf-order__list">
          {order.map((nodeId) => {
            const node = byId.get(nodeId);
            if (!node) return null;
            const next = draft.edges.filter((e) => e.source === nodeId).map((e) => byId.get(e.target));
            return (
              <li key={nodeId} className="wf-order__item">
                <button type="button" className="wf-order__step" onClick={() => setSelected(nodeId)}>
                  <strong>{agentName(node)}</strong>
                  <span className="wf-order__job">{node.job || "No job described yet"}</span>
                </button>
                {next.length > 0 && (
                  <span className="wf-order__next">
                    <ArrowRight size={13} aria-hidden /> hands off to{" "}
                    {next.map((n) => agentName(n)).join(", ")}
                  </span>
                )}
              </li>
            );
          })}
        </ol>
      </section>

      <Drawer
        isOpen={Boolean(editing)}
        title={editing ? `Step: ${agentName(editing)}` : "Step"}
        description="Who does this step, what their job is, and who they hand off to."
        onClose={() => setSelected(null)}
        footer={
          editing && (
            <>
              <button
                type="button"
                className="btn btn--ghost btn--danger drawer__foot-start"
                onClick={() => {
                  update(removeNode(draft.nodes, draft.edges, editing.id));
                  setSelected(null);
                }}
                disabled={draft.nodes.length <= 1}
              >
                <Trash2 size={15} aria-hidden /> Remove step
              </button>
              <button type="button" className="btn btn--primary" onClick={() => setSelected(null)}>
                Done
              </button>
            </>
          )
        }
      >
        {editing && (
          <>
            <div className="field">
              <label className="field__label" htmlFor={`${id}-agent`}>
                Agent
              </label>
              <select
                id={`${id}-agent`}
                className="select"
                value={editing.agent_id}
                onChange={(e) => updateNode(editing.id, { agent_id: e.target.value })}
              >
                {agents.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name} · {ROLE_LABEL[a.role]}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label className="field__label" htmlFor={`${id}-job`}>
                Job in this workflow
              </label>
              <textarea
                id={`${id}-job`}
                className="textarea textarea--short"
                value={editing.job}
                maxLength={1000}
                placeholder="e.g. Write the API endpoints and their tests"
                onChange={(e) => updateNode(editing.id, { job: e.target.value })}
              />
              <span className="field__hint">Every agent sees each teammate's job.</span>
            </div>
            <fieldset className="form-section">
              <legend className="form-section__title">Hands off to</legend>
              <div className="check-list">
                {draft.nodes
                  .filter((n) => n.id !== editing.id)
                  .map((other) => {
                    const isOn = draft.edges.some(
                      (e) => e.source === editing.id && e.target === other.id,
                    );
                    const problem = isOn
                      ? null
                      : edgeProblem(draft.nodes, draft.edges, editing.id, other.id);
                    return (
                      <label key={other.id} className="check" data-disabled={Boolean(problem)}>
                        <input
                          type="checkbox"
                          checked={isOn}
                          disabled={Boolean(problem)}
                          onChange={() => toggleEdge(editing.id, other.id)}
                        />
                        <span className="check__label">{agentName(other)}</span>
                        <span className="check__hint">{problem ?? (other.job || "No job yet")}</span>
                      </label>
                    );
                  })}
              </div>
            </fieldset>
          </>
        )}
      </Drawer>
    </section>
  );
}
