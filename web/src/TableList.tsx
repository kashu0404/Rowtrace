import { useEffect, useState } from "react";
import { fetchFolder, type Folder } from "./graph";

/** The first screen: every SQL file in the folder, with a search box. */
export default function TableList() {
  const [folder, setFolder] = useState<Folder | null>(null);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");

  useEffect(() => {
    document.title = "Rowtrace";
    fetchFolder().then(setFolder, (problem: Error) => setError(problem.message));
  }, []);

  const matches = folder?.files.filter((file) => file.toLowerCase().includes(search.trim().toLowerCase())) ?? [];
  return (
    <main className="tables">
      <h1>Rowtrace</h1>
      {error && <p className="alert" role="alert">{error}</p>}
      {folder && (
        <>
          <p>
            {folder.files.length
              ? `Pick a table in ${folder.folder} to see how it gets made.`
              : `There are no .sql files in ${folder.folder}. Stop Rowtrace and start it with another folder.`}
          </p>
          {folder.files.length > 0 && (
            <input type="search" id="search" aria-label="Search tables" placeholder="Search" value={search} onChange={(e) => setSearch(e.target.value)} />
          )}
          <ul>
            {matches.map((file) => (
              <li key={file}>
                <a href={`#${encodeURIComponent(file)}`}>
                  <b>{file.split("/").at(-1)!.replace(/\.sql$/i, "")}</b>
                  <span>{file}</span>
                </a>
              </li>
            ))}
          </ul>
          {folder.files.length > 0 && !matches.length && <p>No tables match “{search}”.</p>}
        </>
      )}
    </main>
  );
}
