import { stepsByPart, type TableGraph, type View } from "./graph";

interface Props {
  table: TableGraph;
  view: View;
  picked: string | null;
  onPick: (id: string) => void;
}

export default function StepList({ table, view, picked, onPick }: Props) {
  const item = (id: string, text: string) => (
    <button key={id} className={id === picked ? "picked" : ""} title={text} onClick={() => onPick(id)}>
      {text}
    </button>
  );
  const { nodes } = view === "files" ? table.trace : table;
  const all = (type: string) => Object.entries(nodes).filter(([, node]) => node.type === type);
  const files = all("file");
  return (
    <aside className="list" aria-label="Tables and steps">
      <h2>{view === "files" ? "Where it starts" : "Reads from"}</h2>
      {all("table").map(([id, node]) => item(id, node.title))}
      {files.length > 0 && <h2>Made on the way</h2>}
      {files.map(([id, node]) => item(id, node.title))}
      {view !== "files" && stepsByPart(table).map(([part, steps]) => (
        <section key={part}>
          <h2>{part === table.nodes.result.part ? "Final query" : part}</h2>
          {steps.map(([id, step]) => item(id, `${step.title}: ${step.detail}`))}
        </section>
      ))}
      <h2>Finished table</h2>
      {item("result", table.title)}
    </aside>
  );
}
