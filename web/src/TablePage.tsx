import { useEffect, useMemo, useState } from "react";
import Chart from "./Chart";
import Details from "./Details";
import StepList from "./StepList";
import { fetchRows, fetchTable, overview, pageOf, VIEWS, type Graph, type RowCounts, type TableGraph, type View } from "./graph";

function graphFor(table: TableGraph, view: View): Graph {
  if (view === "files") return table.trace;
  return view === "overview" ? overview(table) : table;
}

/** How one table gets made: the chart, with the steps on the left and details on the right. */
export default function TablePage({ id, view }: { id: string; view: View }) {
  const [table, setTable] = useState<TableGraph | null>(null);
  const [error, setError] = useState("");
  const [counts, setCounts] = useState<RowCounts | null>(null); // these arrive after the chart
  const [picked, setPicked] = useState<string | null>(null);
  const shown = useMemo(() => table && graphFor(table, view), [table, view]);
  const rows = (view === "files" ? counts?.trace : counts?.cards) ?? {};
  const name = table?.title ?? id;

  useEffect(() => {
    let current = true; // ignore the answer if another table was opened meanwhile
    fetchTable(id).then(
      (graph) => {
        if (!current) return;
        setTable(graph);
        fetchRows(id).then(
          (found) => current && setCounts(found),
          () => current && setCounts({ cards: {}, trace: {}, notes: ["The rows couldn't be counted."] }),
        );
      },
      (problem: Error) => current && setError(problem.message),
    );
    return () => { current = false; };
  }, [id]);
  useEffect(() => { document.title = `${name} · Rowtrace`; }, [name]);

  function show(next: View) {
    window.location.replace(pageOf(id, next)); // replace, so Back leaves the table instead of the view
    setPicked(null);
  }
  // The list has every step, so picking one there may need the steps view.
  function pickFromList(card: string) {
    if (!shown?.nodes[card]) show("steps");
    setPicked(card);
  }

  return (
    <div className="app">
      <header>
        <h1>{error ? name : `How ${name} gets made`}</h1>
        {table && (
          <nav aria-label="View">
            {(Object.keys(VIEWS) as View[]).map((name) => (
              <button key={name} aria-pressed={view === name} onClick={() => show(name)}>{VIEWS[name]}</button>
            ))}
          </nav>
        )}
        <a href="#">Home</a>
      </header>
      {error && <p className="alert" role="alert">{error}</p>}
      {table && shown && (
        <>
          <StepList table={table} view={view} picked={picked} onPick={pickFromList} />
          <Chart key={view} graph={shown} rows={rows} view={view} picked={picked} onPick={setPicked} />
          <Details table={table} graph={shown} view={view} picked={picked} rows={rows} notes={counts?.notes ?? ["Counting rows on the sample data…"]} />
        </>
      )}
    </div>
  );
}
