// The chart's data: what the API sends, and how it becomes the two views.

export type Change = "drops" | "adds" | "merges";

interface Base {
  title: string;
  part: string | null; // the named part of the query it belongs to
  lines: number[]; // where it is in the SQL
}
export interface StepNode extends Base {
  type: "step";
  detail: string;
  text: string;
  changes: Change[];
}
export interface TableNode extends Base {
  type: "table";
  makers?: string[]; // files that make it: usually one or none, more if the name fits several
}
export interface ResultNode extends Base {
  type: "result";
  columns: string[];
  steps?: StepNode[];
}
// Only in the view across files: another file that makes one of the tables along the way.
export interface FileNode extends Base {
  type: "file";
  file: string;
  sql: string;
  steps: StepNode[];
  missing: string[];
  problem: string; // why it can't be read, if it can't
}
// Only in the overview: one card for a whole named part.
export interface PartNode extends Base {
  type: "part";
  steps: StepNode[];
}
export type GraphNode = StepNode | TableNode | ResultNode | PartNode | FileNode;

export interface Graph {
  nodes: Record<string, GraphNode>;
  edges: [string, string][];
}
export interface TableGraph extends Graph {
  title: string;
  sql: string;
  missing: string[]; // SQL the chart can't show yet
  trace: Graph & { notes: string[] }; // the way back to the first tables, across files
}

export type View = "overview" | "steps" | "files";
export const VIEWS: Record<View, string> = { overview: "Overview", steps: "Steps", files: "Across files" };

/** The address of a table's page. It keeps the view too, so Back and Reload work. */
export const pageOf = (file: string, view: View = "overview") => `#${encodeURIComponent(file)}/${view}`;

export const LABELS: Record<Change, string> = {
  drops: "Can drop rows",
  adds: "Can add rows",
  merges: "Merges rows",
};

export interface Folder {
  folder: string;
  files: string[];
  examples: string[]; // a few good ones to start with
}

async function get<T>(address: string): Promise<T> {
  const response = await fetch(address).catch(() => null);
  const body = await response?.json().catch(() => null);
  if (response?.ok && body) return body;
  throw new Error(body?.detail ?? "Can't reach Rowtrace. Check that it's still running in your terminal.");
}
export const fetchFolder = () => get<Folder>("/api/files");
export const fetchGraph = (file: string) => get<TableGraph>(`/api/graph?file=${encodeURIComponent(file)}`);

/** The steps, grouped by the named part they belong to, in order. */
export function stepsByPart(graph: Graph): [string, [string, StepNode][]][] {
  const parts = new Map<string, [string, StepNode][]>();
  for (const [id, node] of Object.entries(graph.nodes)) {
    if (node.type !== "step") continue;
    const part = node.part ?? "";
    parts.set(part, [...(parts.get(part) ?? []), [id, node]]);
  }
  return [...parts];
}

/** One card per named part. The final query's steps go into the finished table's card. */
export function overview(graph: Graph): Graph {
  const result = graph.nodes.result as ResultNode;
  const home: Record<string, string> = {}; // card in the steps view -> card here
  const nodes: Record<string, GraphNode> = {};
  for (const [id, node] of Object.entries(graph.nodes)) {
    home[id] = id;
    if (node.type !== "step") nodes[id] = node;
  }
  for (const [part, steps] of stepsByPart(graph)) {
    const isFinal = part === result.part;
    const id = isFinal ? "result" : `part:${part}`;
    const inside = steps.map(([, step]) => step);
    const lines = inside.flatMap((step) => step.lines);
    nodes[id] = isFinal
      ? { ...result, steps: inside, lines }
      : { type: "part", title: part, part, steps: inside, lines };
    for (const [stepId] of steps) home[stepId] = id;
  }
  const edges = new Map<string, [string, string]>();
  for (const [a, b] of graph.edges) {
    if (home[a] !== home[b]) edges.set(JSON.stringify([home[a], home[b]]), [home[a], home[b]]);
  }
  return { nodes, edges: [...edges.values()] };
}
