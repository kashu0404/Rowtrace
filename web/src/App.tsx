import { useEffect, useState } from "react";
import Home from "./Home";
import TablePage from "./TablePage";
import { VIEWS, type View } from "./graph";

// The address says what's open, like #marts%2Frevenue.sql/steps. See pageOf in graph.ts.
function readAddress(): { id: string; view: View } {
  const [id, view] = window.location.hash.slice(1).split("/");
  return { id: decodeURIComponent(id), view: view && view in VIEWS ? (view as View) : "overview" };
}

export default function App() {
  const [{ id, view }, setOpen] = useState(readAddress);
  useEffect(() => {
    const onChange = () => setOpen(readAddress());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return id ? <TablePage key={id} id={id} view={view} /> : <Home />;
}
