import { useEffect, useState } from "react";
import Home from "./Home";
import TablePage from "./TablePage";
import { VIEWS, type View } from "./graph";

// The address says what's open, like #marts%2Frevenue.sql/steps. See pageOf in graph.ts.
function readAddress(): { file: string; view: View } {
  const [file, view] = window.location.hash.slice(1).split("/");
  return { file: decodeURIComponent(file), view: view && view in VIEWS ? (view as View) : "overview" };
}

export default function App() {
  const [{ file, view }, setOpen] = useState(readAddress);
  useEffect(() => {
    const onChange = () => setOpen(readAddress());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return file ? <TablePage key={file} file={file} view={view} /> : <Home />;
}
