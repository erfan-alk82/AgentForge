import { Background, BackgroundVariant, Controls, ReactFlow, ReactFlowProvider } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import type { Agent, Provider, Workflow } from "../../api/types";
import { runOrder } from "../../lib/workflow";
import { edgeTypes, nodeTypes, toFlowEdges, toFlowNodes, type NodeActivity } from "./FlowParts";

type Props = {
  workflow: Workflow;
  agents: readonly Agent[];
  providers: readonly Provider[];
  /** Live progress per step (node id). */
  activity: Record<string, NodeActivity>;
};

/** Read-only view of a workflow with each step's progress during a run. */
export function WorkflowGraph({ workflow, agents, providers, activity }: Props) {
  const order = runOrder(workflow.nodes, workflow.edges) ?? workflow.nodes.map((n) => n.id);
  const nodes = toFlowNodes({ nodes: workflow.nodes, order, agents, providers, activity });
  const edges = toFlowEdges(workflow.edges, { activity });
  return (
    <div className="run-graph">
      <ReactFlowProvider>
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          nodesDraggable={false}
          nodesConnectable={false}
          elementsSelectable={false}
          fitView
          fitViewOptions={{ padding: 0.15 }}
          minZoom={0.3}
          maxZoom={1.5}
          aria-label={`${workflow.name}: progress of each step`}
        >
          <Background variant={BackgroundVariant.Dots} gap={20} size={1.2} />
          <Controls showInteractive={false} position="bottom-left" />
        </ReactFlow>
      </ReactFlowProvider>
    </div>
  );
}
