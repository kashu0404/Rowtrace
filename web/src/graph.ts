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
  makers?: string[]; // ids of the tables here that it could be: usually one or none
}
// Rows that the query makes itself, like VALUES (1, 2) or generate_series(1, 10).
export interface MadeNode extends Base {
  type: "made";
}
export interface ResultNode extends Base {
  type: "result";
  columns: string[];
  steps?: StepNode[];
}
// Only in the view across files: another table that is made along the way.
export interface FileNode extends Base {
  type: "file";
  table: string; // its id
  sql: string;
  first_line: number;
  steps: StepNode[];
  missing: string[];
  problem: string; // why it can't be read, if it can't
}
// Only in the overview: one card for a whole named part.
export interface PartNode extends Base {
  type: "part";
  steps: StepNode[];
  last: string; // the step its rows come out of
}
export type GraphNode = StepNode | TableNode | ResultNode | MadeNode | PartNode | FileNode;

export interface Graph {
  nodes: Record<string, GraphNode>;
  edges: [string, string][];
}
export interface TableGraph extends Graph {
  title: string;
  sql: string;
  first_line: number; // where the SQL starts in its file
  missing: string[]; // SQL the chart can't show yet
  trace: Graph & { notes: string[] }; // the way back to the first tables, across files
}

/** How many rows come out of each card, counted on sample data. */
export type Rows = Record<string, number>;
export interface RowCounts {
  cards: Rows;
  trace: Rows; // for the chart across files
  notes: string[];
}

export type View = "overview" | "steps" | "files";
export const VIEWS: Record<View, string> = { overview: "Overview", steps: "Steps", files: "Across files" };

/** The address of a table's page. It keeps the view too, so Back and Reload work. */
export const pageOf = (id: string, view: View = "overview") => `#${encodeURIComponent(id)}/${view}`;

export const LABELS: Record<Change, string> = {
  drops: "Can drop rows",
  adds: "Can add rows",
  merges: "Merges rows",
};

export interface TableInfo {
  id: string; // the file, plus the table's name if the file makes several
  name: string;
  file: string;
}
export interface Folder {
  folder: string;
  tables: TableInfo[];
  examples: string[]; // ids of a few good ones to start with
}

async function get<T>(address: string): Promise<T> {
  const response = await fetch(address).catch(() => null);
  const body = await response?.json().catch(() => null);
  if (response?.ok && body) return body;
  throw new Error(body?.detail ?? "Can't reach Rowtrace. Check that it's still running in your terminal.");
}
export const fetchFolder = () => get<Folder>("/api/tables");
export const fetchTable = (id: string) => get<TableGraph>(`/api/table?id=${encodeURIComponent(id)}`);
export const fetchRows = (id: string) => get<RowCounts>(`/api/rows?id=${encodeURIComponent(id)}`);

export function sayRows(count: number): string {
  const number = count < 1_000_000 ? count.toLocaleString("en") : count.toLocaleString("en", { notation: "compact", maximumFractionDigits: 1 });
  return `${number} ${count === 1 ? "row" : "rows"}`;
}

export function rowsOf(graph: Graph, id: string, rows: Rows): number | undefined {
  const node = graph.nodes[id];
  return rows[node.type === "part" ? node.last : id];
}

/** What happened to the rows at a card, like "1,000 rows in, 825 rows out." */
export function describeRows(graph: Graph, id: string, rows: Rows): string {
  const node = graph.nodes[id];
  const out = rowsOf(graph, id, rows);
  if (out === undefined) {
    const canCount = node.type === "step" && Object.keys(rows).length > 0;
    return canCount ? "These rows can't be counted, because the step doesn't run by itself on the sample data or takes too long." : "";
  }
  if (node.type !== "step") return `${sayRows(out)}.`;

  const sources = graph.edges.filter((edge) => edge[1] === id).map((edge) => edge[0]);
  const mixes = /join$|^Union|^Intersect|^Except/.test(node.title);
  // Other steps can have an inner query feeding them too, but only the first source is their rows.
  const used = mixes ? sources : sources.slice(0, 1);
  const into = used.map((source) => {
    const count = rowsOf(graph, source, rows);
    const from = graph.nodes[source];
    // The first source of a join is the rows so far. The others need a name.
    const name = mixes && source !== used[0] ? ` from ${from.type === "step" ? from.part : from.title}` : "";
    return count === undefined ? null : sayRows(count) + name;
  });
  if (!into.length || into.includes(null)) return `${sayRows(out)} out.`;
  return `${into.join(" and ")} in, ${sayRows(out)} out.`;
}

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
      : { type: "part", title: part, part, steps: inside, lines, last: steps.at(-1)![0] };
    for (const [stepId] of steps) home[stepId] = id;
  }
  const edges = new Map<string, [string, string]>();
  for (const [a, b] of graph.edges) {
    if (home[a] !== home[b]) edges.set(JSON.stringify([home[a], home[b]]), [home[a], home[b]]);
  }
  return { nodes, edges: [...edges.values()] };
}
