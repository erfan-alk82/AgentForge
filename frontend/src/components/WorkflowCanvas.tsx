import { useRef, type PointerEvent as ReactPointerEvent } from "react";
import { Check, Link2, Loader2, X } from "lucide-react";
import type { Agent, Provider, WorkflowEdge, WorkflowNode } from "../api/types";
import { ROLE_LABEL } from "../lib/plan";
import { NODE_HEIGHT, NODE_WIDTH, edgePath } from "../lib/workflow";

export type NodeActivity = "waiting" | "working" | "done";

type Props = {
  nodes: readonly WorkflowNode[];
  edges: readonly WorkflowEdge[];
  agents: readonly Agent[];
  providers: readonly Provider[];
  /** Run view: per-step progress; the canvas is then read-only. */
  activity?: Record<string, NodeActivity>;
  selectedId?: string | null;
  connectFrom?: string | null;
  onSelect?: (id: string) => void;
  onMove?: (id: string, x: number, y: number) => void;
  onStartConnect?: (id: string) => void;
  onRemoveEdge?: (edge: WorkflowEdge) => void;
  /** Accessible name of the whole diagram. */
  label: string;
};

const PAD = 24;
const DRAG_THRESHOLD = 4;
const EDGE_BUTTON_OFFSET = 16;
const ACTIVITY_LABEL: Record<NodeActivity, string> = {
  waiting: "Waiting",
  working: "Working",
  done: "Done",
};

export function WorkflowCanvas({
  nodes,
  edges,
  agents,
  providers,
  activity,
  selectedId,
  connectFrom,
  onSelect,
  onMove,
  onStartConnect,
  onRemoveEdge,
  label,
}: Props) {
  const drag = useRef<{ id: string; dx: number; dy: number; x0: number; y0: number; moved: boolean } | null>(
    null,
  );
  const isEditable = Boolean(onMove);
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const width = Math.max(480, ...nodes.map((n) => n.x + NODE_WIDTH + PAD));
  const height = Math.max(180, ...nodes.map((n) => n.y + NODE_HEIGHT + PAD));

  const agentOf = (node: WorkflowNode) => agents.find((a) => a.id === node.agent_id);
  const modelOf = (agent: Agent | undefined) => {
    const provider = providers.find((p) => p.id === agent?.provider_id);
    return provider ? provider.model : "Task's model";
  };

  const onPointerDown = (event: ReactPointerEvent<HTMLButtonElement>, node: WorkflowNode) => {
    if (!isEditable || event.button !== 0) return;
    drag.current = {
      id: node.id,
      dx: event.clientX - node.x,
      dy: event.clientY - node.y,
      x0: event.clientX,
      y0: event.clientY,
      moved: false,
    };
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const onPointerMove = (event: ReactPointerEvent<HTMLButtonElement>) => {
    const state = drag.current;
    if (!state || !onMove) return;
    const distance = Math.hypot(event.clientX - state.x0, event.clientY - state.y0);
    if (!state.moved && distance < DRAG_THRESHOLD) return;
    state.moved = true;
    onMove(state.id, Math.max(0, event.clientX - state.dx), Math.max(0, event.clientY - state.dy));
  };

  const onPointerUp = (node: WorkflowNode) => {
    const moved = drag.current?.moved ?? false;
    drag.current = null;
    if (!moved) onSelect?.(node.id);
  };

  return (
    <div className="canvas" data-connecting={Boolean(connectFrom)}>
      <div className="canvas__stage" style={{ width, height }} role="group" aria-label={label}>
        <svg className="canvas__edges" width={width} height={height} aria-hidden>
          <defs>
            <marker
              id="canvas-arrow"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="7"
              markerHeight="7"
              orient="auto-start-reverse"
            >
              <path d="M 0 0 L 10 5 L 0 10 z" className="canvas__arrow" />
            </marker>
          </defs>
          {edges.map((edge) => {
            const from = byId.get(edge.source);
            const to = byId.get(edge.target);
            if (!from || !to) return null;
            const isLive = activity?.[edge.source] === "done" && activity?.[edge.target] !== "waiting";
            return (
              <path
                key={`${edge.source}-${edge.target}`}
                d={edgePath(from, to)}
                className="canvas__edge"
                data-live={isLive}
                markerEnd="url(#canvas-arrow)"
              />
            );
          })}
        </svg>
        {onRemoveEdge &&
          edges.map((edge) => {
            const from = byId.get(edge.source);
            const to = byId.get(edge.target);
            if (!from || !to) return null;
            const x = (from.x + NODE_WIDTH + to.x) / 2;
            // Just below the connector, clear of the connect handles on the line.
            const y = (from.y + to.y + NODE_HEIGHT) / 2 + EDGE_BUTTON_OFFSET;
            const names = `${agentOf(from)?.name ?? from.id} to ${agentOf(to)?.name ?? to.id}`;
            return (
              <button
                key={`x-${edge.source}-${edge.target}`}
                type="button"
                className="canvas__edge-remove"
                style={{ left: x, top: y }}
                aria-label={`Remove hand-off from ${names}`}
                title="Remove hand-off"
                onClick={() => onRemoveEdge(edge)}
              >
                <X size={12} aria-hidden />
              </button>
            );
          })}
        {nodes.map((node, index) => {
          const agent = agentOf(node);
          const state = activity?.[node.id];
          const isSource = connectFrom === node.id;
          return (
            <div
              key={node.id}
              className="canvas__node"
              style={{ left: node.x, top: node.y, width: NODE_WIDTH, height: NODE_HEIGHT }}
              data-role={agent?.role ?? "executor"}
              data-selected={selectedId === node.id}
              data-activity={state}
              data-source={isSource}
            >
              <button
                type="button"
                className="canvas__node-main"
                onPointerDown={(e) => onPointerDown(e, node)}
                onPointerMove={onPointerMove}
                onPointerUp={() => onPointerUp(node)}
                onClick={(e) => {
                  // Keyboard activation (pointer clicks are handled on pointer up).
                  if (e.detail === 0) onSelect?.(node.id);
                }}
                disabled={!onSelect}
                aria-label={`Step ${index + 1}: ${agent?.name ?? "Missing agent"}${
                  node.job ? `, ${node.job}` : ""
                }${state ? `, ${ACTIVITY_LABEL[state]}` : ""}`}
              >
                <span className="canvas__node-head">
                  <span className="agent-badge" data-agent={agent?.role ?? "executor"}>
                    {agent ? ROLE_LABEL[agent.role] : "?"}
                  </span>
                  <span className="canvas__node-name">{agent?.name ?? "Missing agent"}</span>
                  {state === "working" && <Loader2 className="spin" size={14} aria-hidden />}
                  {state === "done" && <Check size={14} aria-hidden className="canvas__done" />}
                </span>
                <span className="canvas__node-job">{node.job || "No job described yet"}</span>
                <span className="canvas__node-model">{modelOf(agent)}</span>
              </button>
              {onStartConnect && (
                <button
                  type="button"
                  className="canvas__connect"
                  aria-label={`Connect ${agent?.name ?? node.id} to a next step`}
                  title="Hand off to…"
                  aria-pressed={isSource}
                  onClick={() => onStartConnect(node.id)}
                >
                  <Link2 size={13} aria-hidden />
                </button>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
