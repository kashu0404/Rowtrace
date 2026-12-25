import { useEffect, useState } from "react";
import TableList from "./TableList";
import TablePage from "./TablePage";

// The address says which file is open (#marts/revenue.sql), so Back and Reload work.
const fileInAddress = () => decodeURIComponent(window.location.hash.slice(1));

export default function App() {
  const [file, setFile] = useState(fileInAddress);
  useEffect(() => {
    const onChange = () => setFile(fileInAddress());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return file ? <TablePage key={file} file={file} /> : <TableList />;
}
