import { describe, expect, it } from "vitest";
import type { WorkflowNode } from "../api/types";
import { autoLayout, edgeProblem, layers, nextNodeId, removeNode, runOrder } from "./workflow";

const node = (id: string): WorkflowNode => ({ id, agent_id: "a", job: "", x: 0, y: 0 });
const nodes = ["plan", "api", "docs", "review"].map(node);
const edges = [
  { source: "plan", target: "api" },
  { source: "plan", target: "docs" },
  { source: "api", target: "review" },
  { source: "docs", target: "review" },
];

describe("workflow graph helpers", () => {
  it("orders steps by hand-offs, stable by list order", () => {
    expect(runOrder(nodes, edges)).toEqual(["plan", "api", "docs", "review"]);
    expect(runOrder([node("b"), node("a")], [{ source: "a", target: "b" }])).toEqual(["a", "b"]);
  });

  it("refuses loops, self-links and duplicates", () => {
    expect(edgeProblem(nodes, edges, "review", "plan")).toMatch(/loop/);
    expect(edgeProblem(nodes, edges, "api", "api")).toMatch(/itself/);
    expect(edgeProblem(nodes, edges, "plan", "api")).toMatch(/Already/);
    expect(edgeProblem(nodes, edges, "api", "docs")).toBeNull();
  });

  it("lays steps out in columns after their inputs", () => {
    const placed = Object.fromEntries(autoLayout(nodes, edges).map((n) => [n.id, n]));

    expect(placed.plan.x).toBeLessThan(placed.api.x);
    expect(placed.api.x).toBe(placed.docs.x);
    expect(placed.api.y).not.toBe(placed.docs.y);
    expect(placed.review.x).toBeGreaterThan(placed.api.x);
  });

  it("groups parallel branches into the same column", () => {
    const pairs = edges.map((e) => [e.source, e.target] as const);

    expect(layers(["plan", "api", "docs", "review"], pairs)).toEqual([
      ["plan"],
      ["api", "docs"],
      ["review"],
    ]);
    expect(layers(["a", "b"], [])).toEqual([["a", "b"]]);
  });

  it("removes a step with its connections and picks fresh ids", () => {
    const result = removeNode(nodes, edges, "api");

    expect(result.nodes.map((n) => n.id)).toEqual(["plan", "docs", "review"]);
    expect(result.edges).toHaveLength(2);
    expect(nextNodeId([node("step-2")])).toBe("step-3");
  });
});
