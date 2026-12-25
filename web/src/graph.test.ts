import { expect, test } from "vitest";
import { overview, type Graph, type StepNode, type TableNode } from "./graph";
import { layout } from "./layout";

const step = (part: string): StepNode => ({ type: "step", title: "Filter", detail: "", text: "", changes: ["drops"], part, lines: [1] });
const table: TableNode = { type: "table", title: "", part: null, lines: [] };

// raw -> paid (2 steps) -> join <- customers, then the finished table
const graph: Graph = {
  nodes: {
    raw: table, s1: step("paid"), s2: step("paid"), customers: table, s3: step("Final"),
    result: { type: "result", title: "revenue", columns: [], part: "Final", lines: [] },
  },
  edges: [["raw", "s1"], ["s1", "s2"], ["s2", "s3"], ["customers", "s3"], ["s3", "result"]],
};

test("the overview has one card per part", () => {
  const { nodes, edges } = overview(graph);
  expect(Object.keys(nodes).sort()).toEqual(["customers", "part:paid", "raw", "result"]);
  expect(edges).toEqual([["raw", "part:paid"], ["part:paid", "result"], ["customers", "result"]]);
});

test("the main path is one lane, and a joined table sits below, just before its join", () => {
  const { places, routes } = layout(graph);
  expect(["raw", "s1", "s2", "s3", "result"].map((id) => places[id])).toEqual(
    [0, 1, 2, 3, 4].map((column) => ({ column, lane: 0 })),
  );
  expect(places.customers).toEqual({ column: 2, lane: 1 });
  expect(routes).toEqual(graph.edges.map(() => undefined));
});

test("an arrow that skips a column goes around the cards there", () => {
  // customers feeds revenue, and also feeds the report directly
  const { places, routes } = layout({
    nodes: { customers: table, revenue: table, result: table },
    edges: [["customers", "revenue"], ["revenue", "result"], ["customers", "result"]],
  });
  expect(places.revenue).toEqual({ column: 1, lane: 0 });
  expect(routes).toEqual([undefined, undefined, { lane: 1, first: 1, last: 1 }]);
});
