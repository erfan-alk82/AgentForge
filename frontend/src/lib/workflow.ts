import type { WorkflowEdge, WorkflowNode } from "../api/types";

/** Canvas geometry shared by layout and rendering. */
export const NODE_WIDTH = 216;
export const NODE_HEIGHT = 104;
export const COLUMN_GAP = 84;
export const ROW_GAP = 28;
export const MAX_NODES = 8;

/** Kahn's algorithm, stable by node order (same rule as the backend). Null on a cycle. */
export function runOrder(
  nodes: readonly WorkflowNode[],
  edges: readonly WorkflowEdge[],
): string[] | null {
  const ids = nodes.map((n) => n.id);
  const incoming = new Map(ids.map((id) => [id, 0]));
  for (const e of edges) incoming.set(e.target, (incoming.get(e.target) ?? 0) + 1);
  const ready = ids.filter((id) => incoming.get(id) === 0);
  const order: string[] = [];
  while (ready.length) {
    const id = ready.shift() as string;
    order.push(id);
    for (const e of edges) {
      if (e.source !== id) continue;
      const left = (incoming.get(e.target) ?? 0) - 1;
      incoming.set(e.target, left);
      if (left === 0) ready.push(e.target);
    }
    ready.sort((a, b) => ids.indexOf(a) - ids.indexOf(b));
  }
  return order.length === ids.length ? order : null;
}

/** Why an edge cannot be added, or null when it can. */
export function edgeProblem(
  nodes: readonly WorkflowNode[],
  edges: readonly WorkflowEdge[],
  source: string,
  target: string,
): string | null {
  if (source === target) return "A step cannot hand off to itself.";
  if (edges.some((e) => e.source === source && e.target === target)) return "Already connected.";
  if (!runOrder(nodes, [...edges, { source, target }])) return "That would create a loop.";
  return null;
}

/** Layered left-to-right layout: each step one column after its latest input. */
export function autoLayout(
  nodes: readonly WorkflowNode[],
  edges: readonly WorkflowEdge[],
): WorkflowNode[] {
  const order = runOrder(nodes, edges) ?? nodes.map((n) => n.id);
  const column = new Map<string, number>();
  for (const id of order) {
    const inputs = edges
      .filter((e) => e.target === id)
      .map((e) => (column.get(e.source) ?? 0) + 1);
    column.set(id, Math.max(0, ...inputs));
  }
  const rows = new Map<number, number>();
  const placed = new Map<string, { x: number; y: number }>();
  for (const id of order) {
    const col = column.get(id) ?? 0;
    const row = rows.get(col) ?? 0;
    rows.set(col, row + 1);
    placed.set(id, {
      x: 24 + col * (NODE_WIDTH + COLUMN_GAP),
      y: 24 + row * (NODE_HEIGHT + ROW_GAP),
    });
  }
  return nodes.map((n) => ({ ...n, ...placed.get(n.id) }));
}

/**
 * Columns of a flow: each step sits one column after its latest input, so
 * parallel branches share a column. Steps with unknown ids are ignored.
 */
export function layers(ids: readonly string[], edges: readonly (readonly [string, string])[]): string[][] {
  const known = new Set(ids);
  const links = edges.filter(([s, t]) => known.has(s) && known.has(t));
  const nodes = ids.map((id) => ({ id, agent_id: "", job: "", x: 0, y: 0 }));
  const order = runOrder(nodes, links.map(([source, target]) => ({ source, target }))) ?? [...ids];
  const column = new Map<string, number>();
  for (const id of order) {
    const inputs = links.filter(([, t]) => t === id).map(([s]) => (column.get(s) ?? 0) + 1);
    column.set(id, Math.max(0, ...inputs));
  }
  const columns: string[][] = [];
  for (const id of order) (columns[column.get(id) ?? 0] ??= []).push(id);
  return columns.filter(Boolean);
}

export function nextNodeId(nodes: readonly WorkflowNode[]): string {
  let index = nodes.length + 1;
  while (nodes.some((n) => n.id === `step-${index}`)) index += 1;
  return `step-${index}`;
}

/** Remove a step and every connection that touches it. */
export function removeNode(
  nodes: readonly WorkflowNode[],
  edges: readonly WorkflowEdge[],
  id: string,
): { nodes: WorkflowNode[]; edges: WorkflowEdge[] } {
  return {
    nodes: nodes.filter((n) => n.id !== id),
    edges: edges.filter((e) => e.source !== id && e.target !== id),
  };
}

/** A smooth left-to-right connector between two node boxes. */
export function edgePath(from: WorkflowNode, to: WorkflowNode): string {
  const x1 = from.x + NODE_WIDTH;
  const y1 = from.y + NODE_HEIGHT / 2;
  const x2 = to.x;
  const y2 = to.y + NODE_HEIGHT / 2;
  const bend = Math.max(40, Math.abs(x2 - x1) / 2);
  return `M ${x1} ${y1} C ${x1 + bend} ${y1}, ${x2 - bend} ${y2}, ${x2} ${y2}`;
}
