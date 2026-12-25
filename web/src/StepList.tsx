import { stepsByPart, type TableGraph } from "./graph";

interface Props {
  table: TableGraph;
  picked: string | null;
  onPick: (id: string) => void;
}

export default function StepList({ table, picked, onPick }: Props) {
  const item = (id: string, text: string) => (
    <button key={id} className={id === picked ? "picked" : ""} title={text} onClick={() => onPick(id)}>
      {text}
    </button>
  );
  const sources = Object.entries(table.nodes).filter(([, node]) => node.type === "table");
  return (
    <aside className="list" aria-label="Tables and steps">
      <h2>Source tables</h2>
      {sources.map(([id, node]) => item(id, node.title))}
      {stepsByPart(table).map(([part, steps]) => (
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
