import {
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type DragEvent,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Connection,
  type EdgeChangeset,
  type NodeChangeset,
  type OnBeforeDelete,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  ArrowRight,
  Copy,
  GripVertical,
  LayoutGrid,
  Magnet,
  Map as MapIcon,
  Maximize2,
  Minimize2,
  Redo2,
  Save,
  Search,
  Star,
  Trash2,
  Undo2,
  XCircle,
} from "lucide-react";
import { api, errorMessage } from "../api/client";
import { ClearButton } from "./ui/ClearButton";
import { Select } from "./ui/Select";
import { confirmAction } from "../lib/confirm";
import { toast } from "../lib/toast";
import type { Agent, Provider, Workflow, WorkflowInput, WorkflowNode } from "../api/types";
import { initHistory, record, redo, undo, type History } from "../lib/history";
import { forget, readKept, writeKept } from "../lib/persist";
import { ROLE_LABEL } from "../lib/plan";
import { MAX_NODES, autoLayout, edgeProblem, nextNodeId, removeNode, runOrder } from "../lib/workflow";
import { Drawer } from "./Drawer";
import { Switch } from "./Switch";
import {
  edgeTypes,
  nodeTypes,
  toFlowEdges,
  toFlowNodes,
  type AgentFlowNode,
  type HandoffFlowEdge,
} from "./flow/FlowParts";

type Props = {
  /** The saved workflow, or null for a new one. */
  workflow: Workflow | null;
  agents: readonly Agent[];
  providers: readonly Provider[];
  onSaved: (workflow: Workflow) => void;
  onDeleted: () => void;
  /** More steps for a saved workflow, beside its delete button. */
  actions?: ReactNode;
};

const AGENT_MIME = "application/x-agentforge-agent";
// Theme tokens, so the mini-map follows light and dark mode.
const MINIMAP_COLOR: Record<string, string> = {
  planner: "var(--accent)",
  executor: "var(--text-3)",
  reviewer: "var(--ok)",
};
const GRID = 20;
const STEP_GAP = 280;

function toInput(workflow: Workflow | null, agents: readonly Agent[]): WorkflowInput {
  if (workflow) {
    const { name, description, nodes, edges, delegation } = workflow;
    return { name, description, nodes, edges, delegation };
  }
  const first = agents.find((a) => a.role === "executor") ?? agents[0];
  const nodes = first ? [{ id: "step-1", agent_id: first.id, job: "", x: 40, y: 40 }] : [];
  return { name: "New workflow", description: "", nodes, edges: [], delegation: true };
}

const prefersReducedMotion = () =>
  typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

export function WorkflowEditor(props: Props) {
  return (
    <ReactFlowProvider>
      <Editor {...props} />
    </ReactFlowProvider>
  );
}

function Editor({ workflow, agents, providers, onSaved, onDeleted, actions }: Props) {
  const id = useId();
  const flow = useReactFlow<AgentFlowNode, HandoffFlowEdge>();
  // Unsaved edits (with their undo history) survive visiting other pages; they are
  // tied to the saved version they started from, so a newer save discards them.
  const keepKey = `workflow.draft.${workflow?.id ?? "new"}.${workflow?.updated_at ?? ""}`;
  const [history, setHistory] = useState<History<WorkflowInput>>(() =>
    readKept(keepKey, initHistory(toInput(workflow, agents))),
  );
  useEffect(() => writeKept(keepKey, history, { memoryOnly: true }), [keepKey, history]);
  const draft = history.present;
  const [rfNodes, setRfNodes] = useState<AgentFlowNode[]>([]);
  const [rfEdges, setRfEdges] = useState<HandoffFlowEdge[]>([]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [isFull, setFull] = useState(false);
  const [showMap, setShowMap] = useState(true);
  const [snap, setSnap] = useState(true);
  const [paletteQuery, setPaletteQuery] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setSaving] = useState(false);
  const [isManaging, setManaging] = useState(false);
  const [isNameMissing, setNameMissing] = useState(false);
  const nameRef = useRef<HTMLInputElement>(null);
  // Fit the view once React Flow has rendered the next node positions.
  const shouldFit = useRef(false);

  const saved = useMemo(() => JSON.stringify(toInput(workflow, agents)), [workflow, agents]);
  const isDirty = workflow === null || JSON.stringify(draft) !== saved;
  const order = runOrder(draft.nodes, draft.edges) ?? draft.nodes.map((n) => n.id);
  const byId = new Map(draft.nodes.map((n) => [n.id, n]));
  const agentName = (node: WorkflowNode | undefined) =>
    agents.find((a) => a.id === node?.agent_id)?.name ?? "Missing agent";
  const editing = editingId ? byId.get(editingId) : undefined;
  const selectedIds = rfNodes.filter((n) => n.selected).map((n) => n.id);

  const commit = useCallback(
    (change: (current: WorkflowInput) => WorkflowInput) =>
      setHistory((h) => record(h, change(h.present))),
    [],
  );
  const update = (patch: Partial<WorkflowInput>) => commit((d) => ({ ...d, ...patch }));
  const updateNode = (nodeId: string, patch: Partial<WorkflowNode>) =>
    commit((d) => ({ ...d, nodes: d.nodes.map((n) => (n.id === nodeId ? { ...n, ...patch } : n)) }));

  const removeEdge = useCallback(
    (source: string, target: string) =>
      commit((d) => ({
        ...d,
        edges: d.edges.filter((e) => !(e.source === source && e.target === target)),
      })),
    [commit],
  );

  // Keep React Flow's own node state (selection, measured size) while the draft changes.
  useEffect(() => {
    const next = toFlowNodes({
      nodes: draft.nodes,
      order: runOrder(draft.nodes, draft.edges) ?? draft.nodes.map((n) => n.id),
      agents,
      providers,
      onEdit: setEditingId,
    });
    setRfNodes((previous) =>
      next.map((node) => {
        const old = previous.find((p) => p.id === node.id);
        return old ? { ...old, position: node.position, data: node.data } : node;
      }),
    );
  }, [draft.nodes, draft.edges, agents, providers]);

  useEffect(() => {
    const next = toFlowEdges(draft.edges, { onRemove: removeEdge });
    setRfEdges((previous) =>
      next.map((edge) => ({ ...edge, selected: previous.find((p) => p.id === edge.id)?.selected })),
    );
  }, [draft.edges, removeEdge]);

  useEffect(() => {
    if (!isFull) return;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (event: globalThis.KeyboardEvent) => {
      // Escape closes an open drawer first; it handles its own key.
      if (event.key === "Escape" && !document.querySelector("dialog[open]")) setFull(false);
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = overflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [isFull]);

  const fit = useCallback(() => {
    window.requestAnimationFrame(() =>
      void flow.fitView({ padding: 0.2, duration: prefersReducedMotion() ? 0 : 250 }),
    );
  }, [flow]);

  // Re-fit when the canvas changes size (full screen, window resize, late layout).
  const canvasRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = canvasRef.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => fit());
    observer.observe(element);
    return () => observer.disconnect();
  }, [fit]);

  useEffect(() => {
    if (!shouldFit.current) return;
    shouldFit.current = false;
    fit();
  }, [rfNodes, fit]);

  const connect = (source: string, target: string) => {
    const problem = edgeProblem(draft.nodes, draft.edges, source, target);
    if (problem) {
      setNotice(problem);
      return;
    }
    setNotice(`${agentName(byId.get(source))} now hands off to ${agentName(byId.get(target))}.`);
    commit((d) => ({ ...d, edges: [...d.edges, { source, target }] }));
  };

  const addNode = (agentId: string, position?: { x: number; y: number }) => {
    if (draft.nodes.length >= MAX_NODES) {
      setNotice(`A workflow can have at most ${MAX_NODES} steps.`);
      return;
    }
    const newId = nextNodeId(draft.nodes);
    const last = order.at(-1);
    const right = Math.max(0, ...draft.nodes.map((n) => n.x));
    const at = position ?? { x: draft.nodes.length ? right + STEP_GAP : 40, y: 40 };
    const node: WorkflowNode = { id: newId, agent_id: agentId, job: "", x: Math.round(at.x), y: Math.round(at.y) };
    // Clicking "+" appends to the flow; dropping places a free step to connect yourself.
    const edges = !position && last ? [...draft.edges, { source: last, target: newId }] : draft.edges;
    // A step added off-screen by "+" should come into view.
    if (!position) shouldFit.current = true;
    commit((d) => ({ ...d, nodes: [...d.nodes, node], edges }));
    setNotice(`Added ${agents.find((a) => a.id === agentId)?.name ?? "a step"}. Double-click it to describe its job.`);
  };

  const duplicate = () => {
    if (!selectedIds.length || draft.nodes.length + selectedIds.length > MAX_NODES) return;
    commit((d) => {
      const copies: WorkflowNode[] = [];
      for (const nodeId of selectedIds) {
        const source = d.nodes.find((n) => n.id === nodeId);
        if (!source) continue;
        copies.push({ ...source, id: nextNodeId([...d.nodes, ...copies]), x: source.x + 40, y: source.y + 120 });
      }
      return { ...d, nodes: [...d.nodes, ...copies] };
    });
  };

  const deleteSelected = () => {
    if (!selectedIds.length || selectedIds.length >= draft.nodes.length) return;
    commit((d) => selectedIds.reduce((acc, nodeId) => ({ ...acc, ...removeNode(acc.nodes, acc.edges, nodeId) }), d));
  };

  const arrange = () => {
    shouldFit.current = true;
    commit((d) => ({ ...d, nodes: autoLayout(d.nodes, d.edges) }));
  };

  // React Flow 13 hands over a changeset that applies itself (no applyNodeChanges).
  const onNodesChange = (changes: NodeChangeset<AgentFlowNode>) =>
    setRfNodes((nodes) => changes.applyTo(nodes));
  const onEdgesChange = (changes: EdgeChangeset<HandoffFlowEdge>) =>
    setRfEdges((edges) => changes.applyTo(edges));

  const onBeforeDelete: OnBeforeDelete<AgentFlowNode, HandoffFlowEdge> = async ({ nodes, edges }) =>
    // Keep at least one step; hand-offs can always go.
    nodes.length >= draft.nodes.length ? { nodes: [], edges } : true;

  const onDelete = ({ nodes, edges }: { nodes: AgentFlowNode[]; edges: HandoffFlowEdge[] }) => {
    commit((d) => {
      let next = { ...d, edges: d.edges.filter((e) => !edges.some((x) => x.source === e.source && x.target === e.target)) };
      for (const node of nodes) next = { ...next, ...removeNode(next.nodes, next.edges, node.id) };
      return next;
    });
  };

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    const agentId = event.dataTransfer.getData(AGENT_MIME);
    if (!agentId) return;
    event.preventDefault();
    addNode(agentId, flow.screenToFlowPosition({ x: event.clientX, y: event.clientY }));
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const target = event.target as HTMLElement;
    if (target.closest("input, textarea, select, [contenteditable]")) return;
    const mod = event.ctrlKey || event.metaKey;
    if (mod && event.key.toLowerCase() === "z") {
      event.preventDefault();
      setHistory((h) => (event.shiftKey ? redo(h) : undo(h)));
    } else if (mod && event.key.toLowerCase() === "y") {
      event.preventDefault();
      setHistory(redo);
    } else if (mod && event.key.toLowerCase() === "d") {
      event.preventDefault();
      duplicate();
    }
  };

  const save = async () => {
    if (!draft.name.trim()) {
      setNameMissing(true);
      // The name field is behind the canvas in full screen.
      setFull(false);
      window.requestAnimationFrame(() => nameRef.current?.focus());
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const result = workflow
        ? await api.updateWorkflow(workflow.id, draft)
        : await api.createWorkflow(draft);
      setNotice("Workflow saved.");
      forget(keepKey);
      onSaved(result);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!workflow) return;
    const confirmed = await confirmAction({
      message: `Delete the workflow “${workflow.name}”?`,
      confirmLabel: "Delete workflow",
      tone: "danger",
    });
    if (!confirmed) return;
    try {
      await api.deleteWorkflow(workflow.id);
      toast("Workflow deleted");
      onDeleted();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const makeDefault = async () => {
    if (!workflow || isManaging) return;
    setManaging(true);
    setError(null);
    try {
      onSaved(await api.makeDefaultWorkflow(workflow.id));
      setNotice(`${workflow.name} is now the default for team tasks.`);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setManaging(false);
    }
  };

  const needle = paletteQuery.trim().toLowerCase();
  const palette = agents.filter((a) => !needle || `${a.name} ${a.role} ${a.description}`.toLowerCase().includes(needle));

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
            ref={nameRef}
            id={`${id}-name`}
            className="input wf-editor__name"
            value={draft.name}
            maxLength={80}
            aria-invalid={isNameMissing}
            aria-describedby={isNameMissing ? `${id}-name-error` : undefined}
            onChange={(e) => {
              update({ name: e.target.value });
              setNameMissing(false);
            }}
          />
          {isNameMissing && (
            <span className="field__error" id={`${id}-name-error`}>
              Give the workflow a name.
            </span>
          )}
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
        {workflow && (
          <div className="wf-editor__manage">
            {!workflow.is_default && (
              <button
                type="button"
                className="btn btn--ghost"
                disabled={isManaging}
                onClick={() => void makeDefault()}
              >
                <Star size={15} aria-hidden /> {isManaging ? "Saving…" : "Make default"}
              </button>
            )}
            {actions}
            <button type="button" className="btn btn--ghost btn--danger" onClick={() => void remove()}>
              <Trash2 size={15} aria-hidden /> Delete workflow
            </button>
          </div>
        )}
      </div>

      <div className="studio" data-full={isFull} onKeyDown={onKeyDown}>
        <div className="studio__toolbar" role="toolbar" aria-label="Workflow tools">
          {isFull && <strong dir="auto" className="studio__name">{draft.name}</strong>}
          <div className="studio__group">
            <button type="button" className="tool-btn" onClick={() => setHistory(undo)} disabled={!history.past.length} title="Undo (Ctrl+Z)">
              <Undo2 size={15} aria-hidden /> <span>Undo</span>
            </button>
            <button type="button" className="tool-btn" onClick={() => setHistory(redo)} disabled={!history.future.length} title="Redo (Ctrl+Y)">
              <Redo2 size={15} aria-hidden /> <span>Redo</span>
            </button>
          </div>
          <div className="studio__group">
            <button type="button" className="tool-btn" onClick={arrange} title="Arrange steps by flow">
              <LayoutGrid size={15} aria-hidden /> <span>Arrange</span>
            </button>
            <button type="button" className="tool-btn" onClick={duplicate} disabled={!selectedIds.length} title="Duplicate selection (Ctrl+D)">
              <Copy size={15} aria-hidden /> <span>Duplicate</span>
            </button>
            <button
              type="button"
              className="tool-btn"
              onClick={deleteSelected}
              disabled={!selectedIds.length || selectedIds.length >= draft.nodes.length}
              title="Delete selection (Delete)"
            >
              <Trash2 size={15} aria-hidden /> <span>Delete</span>
            </button>
          </div>
          <div className="studio__group">
            <button type="button" className="tool-btn" aria-pressed={snap} onClick={() => setSnap((v) => !v)} title="Snap to grid">
              <Magnet size={15} aria-hidden /> <span>Snap</span>
            </button>
            <button type="button" className="tool-btn" aria-pressed={showMap} onClick={() => setShowMap((v) => !v)} title="Mini-map">
              <MapIcon size={15} aria-hidden /> <span>Map</span>
            </button>
            <button type="button" className="tool-btn" aria-pressed={isFull} onClick={() => setFull((v) => !v)} title={isFull ? "Exit full screen (Esc)" : "Full screen"}>
              {isFull ? <Minimize2 size={15} aria-hidden /> : <Maximize2 size={15} aria-hidden />}
              <span>{isFull ? "Exit" : "Full screen"}</span>
            </button>
          </div>
          <span className="studio__spacer" />
          <span className="studio__status" role="status">
            {notice ?? `${draft.nodes.length}/${MAX_NODES} steps · ${draft.edges.length} hand-offs`}
          </span>
          <button
            type="button"
            className="btn btn--primary"
            onClick={() => void save()}
            disabled={!isDirty || isSaving || draft.nodes.length === 0}
          >
            <Save size={15} aria-hidden /> {isSaving ? "Saving…" : isDirty ? "Save" : "Saved"}
          </button>
        </div>

        {/* Inside the studio, so that full screen does not hide it. */}
        {error && (
          <div className="notice notice--error" role="alert">
            <XCircle size={16} aria-hidden /> {error}
          </div>
        )}

        <div className="studio__body">
          <aside className="studio__palette" aria-label="Agents">
            <p className="studio__palette-title">Agents</p>
            <div className="search-field">
              <Search size={14} aria-hidden />
              <label className="visually-hidden" htmlFor={`${id}-palette`}>
                Filter agents
              </label>
              <input
                id={`${id}-palette`}
                type="search"
                className="input"
                placeholder="Filter"
                value={paletteQuery}
                onChange={(e) => setPaletteQuery(e.target.value)}
              />
              <ClearButton value={paletteQuery} onClear={() => setPaletteQuery("")} />
            </div>
            <ul className="palette">
              {palette.map((agent) => (
                <li
                  key={agent.id}
                  className="palette__item"
                  draggable
                  onDragStart={(e) => {
                    e.dataTransfer.setData(AGENT_MIME, agent.id);
                    e.dataTransfer.effectAllowed = "copy";
                  }}
                >
                  <GripVertical size={14} aria-hidden className="palette__grip" />
                  <span className="palette__text">
                    <span dir="auto" className="palette__name">{agent.name}</span>
                    <span dir="auto" className="agent-badge" data-agent={agent.role}>
                      {ROLE_LABEL[agent.role]}
                    </span>
                  </span>
                  <button
                    type="button"
                    className="icon-btn palette__add"
                    aria-label={`Add ${agent.name} as the next step`}
                    onClick={() => addNode(agent.id)}
                    disabled={draft.nodes.length >= MAX_NODES}
                  >
                    +
                  </button>
                </li>
              ))}
            </ul>
            <p className="field__hint">Drag onto the canvas, or press + to add it after the last step.</p>
          </aside>

          <div
            ref={canvasRef}
            className="studio__canvas"
            onDragOver={(e) => {
              if (e.dataTransfer.types.includes(AGENT_MIME)) {
                e.preventDefault();
                e.dataTransfer.dropEffect = "copy";
              }
            }}
            onDrop={onDrop}
          >
            <ReactFlow<AgentFlowNode, HandoffFlowEdge>
              nodes={rfNodes}
              edges={rfEdges}
              nodeTypes={nodeTypes}
              edgeTypes={edgeTypes}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onConnect={(c: Connection) => connect(c.source, c.target)}
              isValidConnection={(c) => !edgeProblem(draft.nodes, draft.edges, c.source, c.target)}
              onConnectEnd={(_, state) => {
                // Explain a refused connection (a loop, a duplicate or a self-link).
                if (state.isValid || !state.fromNode || !state.toNode) return;
                const problem = edgeProblem(draft.nodes, draft.edges, state.fromNode.id, state.toNode.id);
                if (problem) setNotice(problem);
              }}
              onNodeDragStop={(_, __, moved) =>
                commit((d) => ({
                  ...d,
                  nodes: d.nodes.map((n) => {
                    const m = moved.find((x) => x.id === n.id);
                    return m ? { ...n, x: Math.round(m.position.x), y: Math.round(m.position.y) } : n;
                  }),
                }))
              }
              onNodeDoubleClick={(_, node) => setEditingId(node.id)}
              onBeforeDelete={onBeforeDelete}
              onDelete={onDelete}
              deleteKeyCode={["Delete", "Backspace"]}
              snapToGrid={snap}
              snapGrid={[GRID, GRID]}
              fitView
              fitViewOptions={{ padding: 0.2 }}
              minZoom={0.3}
              maxZoom={1.75}
              aria-label={`${draft.name} workflow diagram`}
            >
              <Background variant={BackgroundVariant.Dots} gap={GRID} size={1.2} />
              <Controls showInteractive={false} position="bottom-left" />
              {showMap && (
                <MiniMap
                  position="bottom-right"
                  pannable
                  zoomable
                  nodeColor={(node) => MINIMAP_COLOR[(node as AgentFlowNode).data.role ?? "executor"]}
                  nodeStrokeWidth={0}
                  nodeBorderRadius={4}
                  ariaLabel="Mini-map"
                />
              )}
            </ReactFlow>
          </div>
        </div>
      </div>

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
                <button type="button" className="wf-order__step" onClick={() => setEditingId(nodeId)}>
                  <strong dir="auto">{agentName(node)}</strong>
                  <span className="wf-order__job">{node.job || "No job described yet"}</span>
                </button>
                {next.length > 0 && (
                  <span className="wf-order__next">
                    <ArrowRight size={13} aria-hidden /> hands off to {next.map((n) => agentName(n)).join(", ")}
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
        onClose={() => setEditingId(null)}
        footer={
          editing && (
            <>
              <button
                type="button"
                className="btn btn--ghost btn--danger drawer__foot-start"
                onClick={() => {
                  commit((d) => ({ ...d, ...removeNode(d.nodes, d.edges, editing.id) }));
                  setEditingId(null);
                }}
                disabled={draft.nodes.length <= 1}
              >
                <Trash2 size={15} aria-hidden /> Remove step
              </button>
              <button type="button" className="btn btn--primary" onClick={() => setEditingId(null)}>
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
              <Select
                id={`${id}-agent`}
                value={editing.agent_id}
                options={agents.map((a) => ({
                  value: a.id,
                  label: `${a.name} · ${ROLE_LABEL[a.role]}`,
                }))}
                onChange={(next) => updateNode(editing.id, { agent_id: next })}
              />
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
                    const isOn = draft.edges.some((e) => e.source === editing.id && e.target === other.id);
                    const problem = isOn ? null : edgeProblem(draft.nodes, draft.edges, editing.id, other.id);
                    return (
                      <label key={other.id} className="check" data-disabled={Boolean(problem)}>
                        <input
                          type="checkbox"
                          checked={isOn}
                          disabled={Boolean(problem)}
                          onChange={() => (isOn ? removeEdge(editing.id, other.id) : connect(editing.id, other.id))}
                        />
                        <span dir="auto" className="check__label">{agentName(other)}</span>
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
