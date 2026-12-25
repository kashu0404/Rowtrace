import { useEffect, useMemo, useState } from "react";
import Chart from "./Chart";
import Details from "./Details";
import StepList from "./StepList";
import { fetchGraph, overview, type TableGraph } from "./graph";

export type View = "overview" | "steps";

/** How one table gets made: the chart, with the steps on the left and details on the right. */
export default function TablePage({ file }: { file: string }) {
  const [table, setTable] = useState<TableGraph | null>(null);
  const [error, setError] = useState("");
  const [view, setView] = useState<View>("overview");
  const [picked, setPicked] = useState<string | null>(null);
  const shown = useMemo(() => table && (view === "overview" ? overview(table) : table), [table, view]);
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
    setView(next);
    setPicked(null);
  }
  // The list has every step, so picking one there may need the steps view.
  function pickFromList(id: string) {
    if (!shown?.nodes[id]) setView("steps");
    setPicked(id);
  }

  return (
    <div className="app">
      <header>
        <h1>{error ? name : `How ${name} gets made`}</h1>
        {table && (
          <nav aria-label="View">
            <button aria-pressed={view === "overview"} onClick={() => show("overview")}>Overview</button>
            <button aria-pressed={view === "steps"} onClick={() => show("steps")}>Steps</button>
          </nav>
        )}
        <a href="#">All tables</a>
      </header>
      {error && <p className="alert" role="alert">{error}</p>}
      {table && shown && (
        <>
          <StepList table={table} picked={picked} onPick={pickFromList} />
          <Chart key={view} graph={shown} view={view} picked={picked} onPick={setPicked} />
          <Details table={table} node={picked ? shown.nodes[picked] : undefined} />
        </>
      )}
    </div>
  );
}
