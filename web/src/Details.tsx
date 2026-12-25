import { useEffect, useRef, type ReactNode } from "react";
import { sketch } from "./sketch";
import { LABELS, type Change, type GraphNode, type TableGraph } from "./graph";

interface Props {
  table: TableGraph;
  node?: GraphNode;
}

export default function Details({ table, node }: Props) {
  const code = useRef<HTMLPreElement>(null);

  // Scroll the first highlighted line into view, for long queries.
  useEffect(() => {
    code.current?.querySelector(".picked")?.scrollIntoView({ block: "nearest" });
  }, [node]);

  return (
    <aside className="details" aria-label="Details">
      {node ? <About node={node} /> : <Summary table={table} />}
      <pre ref={code}>
        <div>
          {table.sql.trimEnd().split("\n").map((text, i) => (
            <span key={i} className={node?.lines.includes(i + 1) ? "row picked" : "row"}>
              <i>{i + 1}</i>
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
        Made from {count("table", "source table")} in {count("step", "step")}. Pick a card to see what it does and
        where it is in the SQL.
      </p>
      {table.missing.length > 0 && (
        <p className="missing">This chart is incomplete. The query also uses {table.missing.join(", ")}, which Rowtrace can't show yet.</p>
      )}
    </>
  );
}

function About({ node }: { node: GraphNode }) {
  return (
    <>
      <h2>{node.title}</h2>
      {node.type === "table" && <p>A source table. This query reads it but doesn't make it.</p>}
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
