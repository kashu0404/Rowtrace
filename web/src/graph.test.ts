import { expect, test } from "vitest";
import { describeRows, overview, rowsOf, type Graph, type StepNode, type TableNode } from "./graph";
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

test("rows in and out of a step", () => {
  const joined = { ...graph, nodes: { ...graph.nodes, s3: { ...step("Final"), title: "Inner join" }, customers: { ...table, title: "customers" } } };
  const rows = { raw: 1000, s1: 825, s2: 1, customers: 102, s3: 0 };
  expect(describeRows(joined, "s1", rows)).toBe("1,000 rows in, 825 rows out.");
  expect(describeRows(joined, "s3", rows)).toBe("1 row and 102 rows from customers in, 0 rows out.");
  expect(describeRows(joined, "raw", rows)).toBe("1,000 rows.");
  expect(describeRows(joined, "s1", {})).toBe("");
  expect(rowsOf(overview(joined), "part:paid", rows)).toBe(1);
});
