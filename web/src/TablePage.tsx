import { useEffect, useMemo, useState } from "react";
import Chart from "./Chart";
import Details from "./Details";
import StepList from "./StepList";
import { fetchGraph, overview, pageOf, VIEWS, type Graph, type TableGraph, type View } from "./graph";

function graphFor(table: TableGraph, view: View): Graph {
  if (view === "files") return table.trace;
  return view === "overview" ? overview(table) : table;
}

/** How one table gets made: the chart, with the steps on the left and details on the right. */
export default function TablePage({ file, view }: { file: string; view: View }) {
  const [table, setTable] = useState<TableGraph | null>(null);
  const [error, setError] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const shown = useMemo(() => table && graphFor(table, view), [table, view]);
  const name = table?.title ?? file;

  useEffect(() => {
    let current = true; // ignore the answer if another file was opened meanwhile
    fetchGraph(file).then(
      (graph) => current && setTable(graph),
      (problem: Error) => current && setError(problem.message),
    );
    return () => { current = false; };
  }, [file]);
  useEffect(() => { document.title = `${name} · Rowtrace`; }, [name]);

  function show(next: View) {
    window.location.replace(pageOf(file, next)); // replace, so Back leaves the table instead of the view
    setPicked(null);
  }
  // The list has every step, so picking one there may need the steps view.
  function pickFromList(id: string) {
    if (!shown?.nodes[id]) show("steps");
    setPicked(id);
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
          <Chart key={view} graph={shown} view={view} picked={picked} onPick={setPicked} />
          <Details table={table} view={view} node={picked ? shown.nodes[picked] : undefined} />
        </>
      )}
    </div>
  );
}
