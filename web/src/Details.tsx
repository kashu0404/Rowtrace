import { useEffect, useRef, type ReactNode } from "react";
import { sketch } from "./sketch";
import { describeRows, LABELS, pageOf, type Change, type FileNode, type Graph, type GraphNode, type Rows, type TableGraph, type TableNode, type View } from "./graph";

interface Props {
  table: TableGraph;
  graph: Graph;
  view: View;
  picked: string | null;
  rows: Rows;
  notes: string[]; // about the row counts
}

export default function Details({ table, graph, view, picked, rows, notes }: Props) {
  const node = picked ? graph.nodes[picked] : undefined;
  const code = useRef<HTMLPreElement>(null);
  const { sql, first_line } = node?.type === "file" ? node : table;
  const summary = view === "files" ? <TraceSummary table={table} /> : <Summary table={table} />;

  // Scroll the first highlighted line into view, for long queries.
  useEffect(() => {
    code.current?.querySelector(".picked")?.scrollIntoView({ block: "nearest" });
  }, [node]);

  return (
    <aside className="details" aria-label="Details">
      {node ? <About node={node} rows={describeRows(graph, picked!, rows)} /> : summary}
      {!node && notes.map((note) => <p key={note} className="note">{note}</p>)}
      <pre ref={code}>
        <div>
          {sql.trimEnd().split("\n").map((text, i) => (
            <span key={i} className={node?.lines.includes(i + 1) ? "row picked" : "row"}>
              <i>{first_line + i}</i>
              {colourSql(text)}
              {"\n"}
            </span>
          ))}
        </div>
      </pre>
    </aside>
  );
}

function Summary({ table }: { table: TableGraph }) {
  const count = (type: string, word: string) => {
    const n = Object.values(table.nodes).filter((node) => node.type === type).length;
    return `${n} ${word}${n === 1 ? "" : "s"}`;
  };
  return (
    <>
      <h2>{table.title}</h2>
      <p>
        Made from {count("table", "table")} in {count("step", "step")}. Pick a card to see what it does and
        where it is in the SQL.
      </p>
      <Missing missing={table.missing} />
    </>
  );
}

function TraceSummary({ table }: { table: TableGraph }) {
  const { nodes, notes } = table.trace;
  const files = Object.values(nodes).filter((node) => node.type === "file").length;
  return (
    <>
      <h2>{table.title}</h2>
      <p>
        {files > 0
          ? `Built on ${files} other table${files === 1 ? "" : "s"} from your files. Data starts on the left and ends up here. Pick a card to see its SQL.`
          : "Nothing in this folder makes the tables it reads."}
      </p>
      {notes.map((note) => <p key={note} className="missing">{note}</p>)}
    </>
  );
}

function Missing({ missing }: { missing: string[] }) {
  if (!missing.length) return null;
  return <p className="missing">This chart is incomplete. The query also uses {missing.join(", ")}, which Rowtrace can't show yet.</p>;
}

function AboutTable({ node }: { node: TableNode }) {
  const makers = node.makers ?? [];
  if (makers.length === 1) return <><p>Made in {makers[0]}.</p><OpenTable id={makers[0]} name={node.title} /></>;
  if (makers.length > 1) return <p>{makers.join(" and ")} could each make this table, so Rowtrace hasn't picked one.</p>;
  return <p>A source table. No file in this folder makes it.</p>;
}

function AboutFile({ node }: { node: FileNode }) {
  return (
    <>
      <p>Made in {node.table}.</p>
      {node.problem ? <p className="missing">{node.problem}</p> : <OpenTable id={node.table} name={node.title} />}
      <Missing missing={node.missing} />
    </>
  );
}

const OpenTable = ({ id, name }: { id: string; name: string }) => <p><a href={pageOf(id)}>See how {name} gets made</a></p>;

function About({ node, rows }: { node: GraphNode; rows: string }) {
  return (
    <>
      <h2>{node.title}</h2>
      {rows && <p className="flow">{rows}</p>}
      {node.type === "table" && <AboutTable node={node} />}
      {node.type === "made" && <p>Rows that this query makes itself, without reading a table.</p>}
      {node.type === "file" && <AboutFile node={node} />}
      {node.type === "result" && <p>The finished table. Columns: {node.columns.join(", ")}</p>}
      {node.type === "step" && (
        <>
          <p><code>{node.detail}</code></p>
          <p>{node.text}</p>
          <div className="picture">
            {node.changes.map((change) => <span key={change} className={`effect ${change}`}>{LABELS[change]}</span>)}
            <Picture changes={node.changes} />
          </div>
        </>
      )}
      {"steps" in node && node.steps?.map((step, i) => <p key={i}>{step.title}: {step.text}</p>)}
    </>
  );
}

/** Rows as lines: one ends when rows drop, one splits when they repeat, pairs join when they merge. */
function Picture({ changes }: { changes: Change[] }) {
  const line = (key: string, from: number, to: number, change?: Change) => (
    <path key={key} className={change} d={sketch(`M20 ${from}L110 ${from}C160 ${from} 150 ${to} 200 ${to}L280 ${to}`, from, 0.8)} />
  );
  const rows = [18, 38, 58, 78];
  return (
    <svg viewBox="0 0 300 96" aria-hidden="true">
      {changes.includes("merges")
        ? rows.map((y, i) => line(`${y}`, y, i < 2 ? 28 : 68, "merges"))
        : rows.map((y, i) =>
            i === 2 && changes.includes("drops")
              ? <path key={y} className="drops" d={sketch(`M20 ${y}L140 ${y}M133 ${y - 7}L147 ${y + 7}M147 ${y - 7}L133 ${y + 7}`, y, 0.8)} />
              : line(`${y}`, y, y),
          )}
      {changes.includes("adds") && line("extra", 18, 28, "adds")}
    </svg>
  );
}

const WORDS =
  /('(?:[^']|'')*')|\b(with|as|select|distinct|from|where|and|or|not|in|is|null|true|false|left|right|full|inner|outer|cross|join|on|using|group|order|by|having|limit|union|all|case|when|then|else|end|over|partition|sum|count|min|max|avg|coalesce|cast|between|like|asc|desc|create|table)\b/gi;

function colourSql(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  let end = 0;
  for (const match of text.matchAll(WORDS)) {
    out.push(text.slice(end, match.index));
    out.push(<span key={match.index} className={match[1] ? "string" : "keyword"}>{match[0]}</span>);
    end = match.index + match[0].length;
  }
  return [...out, text.slice(end)];
}
