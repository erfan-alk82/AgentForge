import {
  BaseEdge,
  EdgeLabelRenderer,
  getBezierPath,
  Handle,
  MarkerType,
  Position,
  type Edge,
  type EdgeProps,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import { Check, Loader2, Pencil, X } from "lucide-react";
import type { Agent, Provider, WorkflowEdge, WorkflowNode } from "../../api/types";
import { ROLE_LABEL } from "../../lib/plan";
import { NODE_WIDTH } from "../../lib/workflow";
import { modelLabel } from "../../lib/format";

export type NodeActivity = "waiting" | "working" | "done" | "stopped";

export type AgentNodeData = {
  step: number;
  agentName: string;
  role: Agent["role"] | null;
  job: string;
  model: string;
  activity?: NodeActivity;
  onEdit?: (id: string) => void;
};
export type AgentFlowNode = Node<AgentNodeData, "agent">;

export type HandoffData = {
  onRemove?: (source: string, target: string) => void;
  isLive?: boolean;
};
export type HandoffFlowEdge = Edge<HandoffData, "handoff">;

const ACTIVITY_LABEL: Record<NodeActivity, string> = {
  waiting: "Waiting",
  working: "Working",
  stopped: "Stopped",
  done: "Done",
};

function AgentNode({ id, data, selected }: NodeProps<AgentFlowNode>) {
  const role = data.role ?? "executor";
  const status = data.activity ? `, ${ACTIVITY_LABEL[data.activity]}` : "";
  return (
    <div
      className="flow-node"
      style={{ width: NODE_WIDTH }}
      data-role={role}
      data-selected={selected}
      data-activity={data.activity}
      aria-label={`Step ${data.step}: ${data.agentName}${data.job ? `, ${data.job}` : ""}${status}`}
    >
      <Handle type="target" position={Position.Left} className="flow-handle" />
      <div className="flow-node__head">
        <span className="flow-node__step" aria-hidden>
          {data.step}
        </span>
        <span dir="auto" className="agent-badge" data-agent={role}>
          {data.role ? ROLE_LABEL[data.role] : "?"}
        </span>
        <span dir="auto" className="flow-node__name">{data.agentName}</span>
        {data.activity === "working" && <Loader2 className="spin" size={14} aria-hidden />}
        {data.activity === "done" && <Check size={14} aria-hidden className="flow-node__done" />}
        {data.activity === "stopped" && <X size={14} aria-hidden className="flow-node__stopped" />}
        {data.onEdit && (
          <button
            type="button"
            className="flow-node__edit nodrag"
            aria-label={`Edit step ${data.step}: ${data.agentName}`}
            onClick={() => data.onEdit?.(id)}
          >
            <Pencil size={12} aria-hidden />
          </button>
        )}
      </div>
      <p className="flow-node__job">{data.job || "No job described yet"}</p>
      <p className="flow-node__model">{data.model}</p>
      <Handle type="source" position={Position.Right} className="flow-handle" />
    </div>
  );
}

function HandoffEdge({
  id,
  source,
  target,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  markerEnd,
  selected,
  data,
}: EdgeProps<HandoffFlowEdge>) {
  const [path, labelX, labelY] = getBezierPath({
    sourceX,
    sourceY,
    targetX,
    targetY,
    sourcePosition,
    targetPosition,
  });
  const classes = ["flow-edge", selected && "flow-edge--selected", data?.isLive && "flow-edge--live"];
  return (
    <>
      <BaseEdge
        id={id}
        path={path}
        markerEnd={markerEnd}
        className={classes.filter(Boolean).join(" ")}
      />
      {data?.onRemove && (
        <EdgeLabelRenderer>
          <button
            type="button"
            className="flow-edge__remove nodrag nopan"
            data-selected={selected}
            style={{ transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)` }}
            aria-label="Remove this hand-off"
            title="Remove hand-off"
            onClick={() => data.onRemove?.(source, target)}
          >
            <X size={11} aria-hidden />
          </button>
        </EdgeLabelRenderer>
      )}
    </>
  );
}

export const nodeTypes = { agent: AgentNode };
export const edgeTypes = { handoff: HandoffEdge };

type ToNodes = {
  nodes: readonly WorkflowNode[];
  order: readonly string[];
  agents: readonly Agent[];
  providers: readonly Provider[];
  activity?: Record<string, NodeActivity>;
  onEdit?: (id: string) => void;
};

export function toFlowNodes({
  nodes,
  order,
  agents,
  providers,
  activity,
  onEdit,
}: ToNodes): AgentFlowNode[] {
  return nodes.map((node) => {
    const agent = agents.find((a) => a.id === node.agent_id);
    const provider = providers.find((p) => p.id === agent?.provider_id);
    return {
      id: node.id,
      type: "agent",
      position: { x: node.x, y: node.y },
      data: {
        step: order.indexOf(node.id) + 1,
        agentName: agent?.name ?? "Missing agent",
        role: agent?.role ?? null,
        job: node.job,
        model: provider ? modelLabel(provider.name, provider.model) : "Task's model",
        activity: activity?.[node.id],
        onEdit,
      },
    };
  });
}

export function toFlowEdges(
  edges: readonly WorkflowEdge[],
  options: { onRemove?: HandoffData["onRemove"]; activity?: Record<string, NodeActivity> } = {},
): HandoffFlowEdge[] {
  return edges.map((edge) => ({
    id: `${edge.source}->${edge.target}`,
    source: edge.source,
    target: edge.target,
    type: "handoff",
    markerEnd: { type: MarkerType.ArrowClosed, width: 18, height: 18 },
    data: {
      onRemove: options.onRemove,
      isLive:
        options.activity?.[edge.source] === "done" && options.activity?.[edge.target] !== "waiting",
    },
  }));
}
