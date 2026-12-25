import { useEffect, useState, type FormEvent } from "react";
import { fetchFolder, pageOf, type Folder } from "./graph";
import { sketch } from "./sketch";

const UNDERLINE = sketch("M4 10C90 4 210 14 316 7", 7, 1.6);

/** The front page: what Rowtrace is, a search box and a few tables to start with. */
export default function Home() {
  const [folder, setFolder] = useState<Folder | null>(null);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [showAll, setShowAll] = useState(false);

  useEffect(() => {
    document.title = "Rowtrace";
    fetchFolder().then(setFolder, (problem: Error) => setError(problem.message));
  }, []);

  const tables = folder?.tables ?? [];
  const examples = (folder?.examples ?? []).map((id) => tables.find((table) => table.id === id)!);
  const words = search.trim().toLowerCase();
  const matches = tables.filter(({ name, file }) => `${name} ${file}`.toLowerCase().includes(words));

  // Matches appear while typing, so the button opens the table once it's clear which one is meant.
  function onSubmit(event: FormEvent) {
    event.preventDefault();
    const exact = matches.filter(({ name }) => name.toLowerCase() === words);
    if (!words) setShowAll(true);
    else if (matches.length === 1) window.location.hash = pageOf(matches[0].id);
    else if (exact.length === 1) window.location.hash = pageOf(exact[0].id);
  }

  return (
    <main className="home">
      <h1>Rowtrace</h1>
      <svg viewBox="0 0 320 18" aria-hidden="true"><path d={UNDERLINE} /></svg>
      <p>See how any table gets made. Point Rowtrace at your SQL files, pick a table, and follow its rows step by step.</p>
      {error && <p className="alert" role="alert">{error}</p>}
      {folder && !tables.length && (
        <p className="alert">There are no .sql files in {folder.folder}. Stop Rowtrace and start it with another folder.</p>
      )}
      {folder && tables.length > 0 && (
        <>
          <form role="search" onSubmit={onSubmit}>
            <input type="search" aria-label="Find a table" placeholder="Find a table" value={search} onChange={(e) => setSearch(e.target.value)} />
            <button>Search</button>
          </form>
          <div className="below">
            {words || showAll ? (
              <>
                {matches.length > 0 ? (
                  <ul>
                    {matches.map(({ id, name, file }) => (
                      <li key={id}>
                        <a href={pageOf(id)}><b>{name}</b><span>{file}</span></a>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p role="status">No tables match “{search}”.</p>
                )}
                {!words && <button className="link" onClick={() => setShowAll(false)}>Show fewer</button>}
              </>
            ) : (
              <>
                <h2>Try one of these</h2>
                <nav aria-label="Examples">
                  {examples.map(({ id, name, file }) => <a key={id} href={pageOf(id)} title={file}>{name}</a>)}
                </nav>
                {tables.length > examples.length && (
                  <button className="link" onClick={() => setShowAll(true)}>See all {tables.length} tables in {folder.folder}</button>
                )}
              </>
            )}
          </div>
        </>
      )}
    </main>
  );
}
