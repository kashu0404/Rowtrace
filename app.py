"""Rowtrace runs on your own computer: it reads a folder of SQL files and opens the page.

Usage: python app.py path/to/your/sql
"""

import argparse
import os
import threading
import webbrowser
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from sqlglot.errors import SqlglotError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from graph import build_graph

PAGE = Path(__file__).parent / "web" / "dist"  # the built React page
SKIP = {"node_modules", "venv", "__pycache__"}  # hidden folders are skipped too


def find_sql_files(folder: Path) -> list[str]:
    """Every .sql file under the folder, as a path relative to it."""
    found = []
    for here, folders, files in os.walk(folder):
        folders[:] = [f for f in folders if f not in SKIP and not f.startswith(".")]
        for name in files:
            if name.lower().endswith(".sql"):
                found.append((Path(here) / name).relative_to(folder).as_posix())
    return sorted(found)


def create_app(folder: Path) -> FastAPI:
    app = FastAPI(title="Rowtrace")
    # Only answer to this computer's own names, so other websites can't read your files through it.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.get("/api/files")
    def files() -> dict:
        return {"folder": folder.resolve().name, "files": find_sql_files(folder)}

    @app.get("/api/graph")
    def graph(file: str) -> dict:
        # Only open files from the list, so a path like ../../secrets can't be read.
        if file not in find_sql_files(folder):
            raise HTTPException(404, f"There's no {file} in this folder.")
        sql = (folder / file).read_text(encoding="utf-8-sig", errors="replace")
        try:
            return build_graph(sql, Path(file).stem)
        except SqlglotError as error:
            raise HTTPException(400, describe(error))
        except ValueError as error:
            raise HTTPException(400, str(error))

    if PAGE.exists():
        app.mount("/", StaticFiles(directory=PAGE, html=True))
    return app


def describe(error: SqlglotError) -> str:
    """sqlglot's own messages are written for a terminal, so say it more simply."""
    problems = getattr(error, "errors", None)
    line = problems[0].get("line") if problems else None
    where = f" near line {line}" if line else ""
    return f"Rowtrace couldn't read this file{where}. It expects Postgres-style SQL."


def main() -> None:
    parser = argparse.ArgumentParser(description="See how the tables in your SQL files get made.")
    parser.add_argument("folder", type=Path, help="the folder with your .sql files")
    parser.add_argument("--port", type=int, default=8000)
    options = parser.parse_args()
    if not options.folder.is_dir():
        parser.error(f"{options.folder} isn't a folder")

    address = f"http://127.0.0.1:{options.port}"
    print(f"Rowtrace is at {address}. Press Ctrl+C to stop it.")
    threading.Timer(1, webbrowser.open, [address]).start()  # give the server a second to start
    uvicorn.run(create_app(options.folder), host="127.0.0.1", port=options.port, log_level="warning")


if __name__ == "__main__":
    main()
