"""Rowtrace runs on your own computer: it reads a folder of SQL files and opens the page.

Usage: python app.py path/to/your/sql
"""

import argparse
import logging
import os
import threading
import webbrowser
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from lineage import SqlTable, build_table, pick_examples, read_file
from samples import ENDINGS, count_rows, find_data

PAGE = Path(__file__).parent / "web" / "dist"  # the built React page
SKIP = {"node_modules", "venv", "__pycache__"}  # hidden folders are skipped too


def find_files(folder: Path, endings: tuple[str, ...]) -> list[str]:
    """Every file under the folder with one of these endings, as a path relative to it."""
    found = []
    for here, folders, files in os.walk(folder):
        folders[:] = [f for f in folders if f not in SKIP and not f.startswith(".")]
        for name in files:
            if name.lower().endswith(endings):
                found.append((Path(here) / name).relative_to(folder).as_posix())
    return sorted(found)


def read_folder(folder: Path) -> list[SqlTable]:
    """Every table that the files in the folder make."""
    tables = []
    for path in find_files(folder, (".sql",)):
        try:
            sql = (folder / path).read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            tables.append(SqlTable(path, path, Path(path).stem, "", problem="Rowtrace couldn't open this file."))
        else:
            tables += read_file(path, sql)
    return tables


def create_app(folder: Path, data_folder: Path | None = None) -> FastAPI:
    app = FastAPI(title="Rowtrace")
    # Only answer to this computer's own names, so other websites can't read your files through it.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.get("/api/tables")
    def list_tables() -> dict:
        tables = read_folder(folder)
        return {
            "folder": folder.resolve().name,
            "tables": [{"id": table.id, "name": table.makes, "file": table.file} for table in tables],
            "examples": pick_examples(tables),
        }

    def open_table(id: str) -> tuple[SqlTable, list[SqlTable]]:
        # Only tables from the list can be opened, so a path like ../../secrets can't be read.
        tables = read_folder(folder)
        table = next((table for table in tables if table.id == id), None)
        if table is None:
            raise HTTPException(404, f"There's no {id} in this folder.")
        if table.problem:
            raise HTTPException(400, table.problem)
        return table, tables

    @app.get("/api/table")
    def show_table(id: str) -> dict:
        return build_table(*open_table(id))

    # On its own, because running the SQL can take a while and the chart shouldn't have to wait.
    @app.get("/api/rows")
    def show_rows(id: str) -> dict:
        place = data_folder or folder
        return count_rows(*open_table(id), find_data([place / path for path in find_files(place, ENDINGS)]))

    if PAGE.exists():
        app.mount("/", StaticFiles(directory=PAGE, html=True))
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="See how the tables in your SQL files get made.")
    parser.add_argument("folder", type=Path, help="the folder with your .sql files")
    parser.add_argument("--data", type=Path, help="a folder with sample data, if it isn't in the same place")
    parser.add_argument("--port", type=int, default=8000)
    options = parser.parse_args()
    if not options.folder.is_dir():
        parser.error(f"{options.folder} isn't a folder")
    if options.data and not options.data.is_dir():
        parser.error(f"{options.data} isn't a folder")

    logging.getLogger("sqlglot").setLevel(logging.ERROR)  # the page says what it can't read
    address = f"http://127.0.0.1:{options.port}"
    print(f"Rowtrace is at {address}. Press Ctrl+C to stop it.")
    threading.Timer(1, webbrowser.open, [address]).start()  # give the server a second to start
    uvicorn.run(create_app(options.folder, options.data), host="127.0.0.1", port=options.port, log_level="warning")


if __name__ == "__main__":
    main()
