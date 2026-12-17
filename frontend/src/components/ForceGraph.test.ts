import { describe, expect, it } from "vitest";

import type { GraphNode } from "../api/types";
import { layoutGraph } from "./ForceGraph";

const nodes: GraphNode[] = [
  { id: "a", node_type: "hypothesis", ref_id: "h1", label: "A", metadata: {} },
  { id: "b", node_type: "finding", ref_id: "f1", label: "B", metadata: {} },
  { id: "c", node_type: "observation", ref_id: "o1", label: "C", metadata: {} },
];

describe("layoutGraph", () => {
  it("is deterministic for the same input", () => {
    const first = layoutGraph(nodes, [{ source: "a", target: "b" }]);
    const second = layoutGraph(nodes, [{ source: "a", target: "b" }]);
    expect(first.map((n) => [n.id, n.x, n.y])).toEqual(second.map((n) => [n.id, n.x, n.y]));
  });

  it("keeps all nodes inside the viewport", () => {
    const positioned = layoutGraph(nodes, [
      { source: "a", target: "b" },
      { source: "b", target: "c" },
    ]);
    for (const node of positioned) {
      expect(node.x).toBeGreaterThanOrEqual(28);
      expect(node.x).toBeLessThanOrEqual(800 - 28);
      expect(node.y).toBeGreaterThanOrEqual(28);
      expect(node.y).toBeLessThanOrEqual(560 - 28);
    }
  });

  it("uses edges in the layout", () => {
    const many: GraphNode[] = Array.from({ length: 8 }, (_, index) => ({
      id: `n${index}`,
      node_type: "finding",
      ref_id: `r${index}`,
      label: `node ${index}`,
      metadata: {},
    }));
    const edges = [{ source: "n0", target: "n1" }];
    const without = layoutGraph(many, []).map((node) => [node.id, node.x, node.y]);
    const withEdge = layoutGraph(many, edges).map((node) => [node.id, node.x, node.y]);
    expect(withEdge).not.toEqual(without);
  });

  it("handles an empty graph", () => {
    expect(layoutGraph([], [])).toEqual([]);
  });
});
