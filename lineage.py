"""Follow a table back through the files it's built from, to where its data starts."""

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import PurePosixPath

from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.scope import traverse_scope

from graph import build_graph
from rowtrace import full_name, parse, read_query


@dataclass(frozen=True)
class SqlFile:
    path: str
    sql: str
    makes: str  # the table it makes, like "revenue" or "marts.revenue"
    reads: dict[str, str] = field(default_factory=dict)  # lowercase name -> the name as written
    problem: str = ""  # why it can't be read


@lru_cache(maxsize=None)  # reading SQL is slow, so only do it again when a file changes
def read_file(path: str, sql: str) -> SqlFile:
    makes = PurePosixPath(path).stem
    try:
        statement = parse(sql)
        if isinstance(statement, (exp.Create, exp.Insert)):
            makes = full_name(statement.find(exp.Table))
        return SqlFile(path, sql, makes, find_reads(read_query(sql)))
    except (SqlglotError, ValueError, RecursionError) as error:
        return SqlFile(path, sql, makes, problem=describe(error))


def find_reads(query: exp.Query) -> dict[str, str]:
    """The real tables a query reads, wherever they are in it. Named parts (WITH ...) don't count."""
    tables = [
        source
        for scope in traverse_scope(query)
        for source in scope.sources.values()
        if isinstance(source, exp.Table) and source.name
    ]
    tables.sort(key=lambda table: table.this.meta.get("start", 0))  # in the order they're written
    return {full_name(table).lower(): full_name(table) for table in tables}


def describe(error: Exception) -> str:
    """sqlglot's own messages are written for a terminal, so say it more simply."""
    if isinstance(error, ValueError) and not isinstance(error, SqlglotError):
        return str(error)
    problems = getattr(error, "errors", None)
    line = problems[0].get("line") if problems else None
    where = f" near line {line}" if line else ""
    return f"Rowtrace couldn't read this file{where}. It expects Postgres-style SQL."


def find_makers(table: str, reader: SqlFile, files: list[SqlFile]) -> list[SqlFile]:
    """The files that could make this table. More than one means the name alone can't settle it."""
    schema, _, name = table.lower().rpartition(".")
    found, exact = [], []
    for file in files:
        its_schema, _, its_name = file.makes.lower().rpartition(".")
        if file.path == reader.path or its_name != name:
            continue
        if schema and its_schema and schema != its_schema:
            continue
        # orders.sql often cleans up raw.orders, so it can't be what makes raw.orders.
        if schema and not its_schema and table.lower() in file.reads:
            continue
        found.append(file)
        # A file that doesn't name a schema may sit in a folder that does, like raw/orders.sql.
        if schema and schema in (its_schema, PurePosixPath(file.path).parent.name.lower()):
            exact.append(file)
    found = exact or found
    return [file for file in found if not file.problem] or found


def pick_examples(files: list[SqlFile], most: int = 4) -> list[str]:
    """Good tables to look at first: the ones that read the most tables made by other files."""
    def last_word(table: str) -> str:
        return table.lower().rpartition(".")[2]

    made = {last_word(file.makes) for file in files}

    def score(file: SqlFile) -> tuple[int, int]:
        tables = {last_word(table) for table in file.reads}
        return len(tables & made - {last_word(file.makes)}), len(tables)

    readable = [file for file in files if not file.problem]
    return [file.path for file in sorted(readable, key=score, reverse=True)[:most]]


def build_trace(start: SqlFile, files: list[SqlFile]) -> dict:
    """The flow chart across files: one card per file, and one per table that no file makes."""
    nodes = {}
    edges = []
    loops = []
    path = []  # the files between the finished table and the one being looked at

    def visit(file: SqlFile) -> str:
        card = "result" if file is start else f"file:{file.path}"
        if card in nodes:
            return card
        path.append(file)
        for key, table in file.reads.items():
            makers = find_makers(table, file, files)
            if len(makers) == 1 and makers[0] in path:
                # Following it again would never end, so stop here and say so.
                loops.append(f"{makers[0].path} and {file.path}")
                continue
            if len(makers) == 1:
                source = visit(makers[0])
            else:
                source = f"table:{key}"
                nodes[source] = {
                    "type": "table", "title": table, "part": None, "lines": [],
                    "makers": [maker.path for maker in makers],
                }
            if [source, card] not in edges:
                edges.append([source, card])
        path.pop()
        nodes[card] = file_card(file, "result" if file is start else "file")
        return card

    visit(start)
    notes = [f"{loop} depend on each other, so the chart leaves out the link that closes the loop." for loop in loops]
    unread = [file.path for file in files if file.problem and f"file:{file.path}" not in nodes]
    if unread:
        more = f" and {len(unread) - 3} more" if len(unread) > 3 else ""
        notes.append(f"A link could be missing, because Rowtrace can't read {', '.join(unread[:3])}{more}.")
    return {"nodes": nodes, "edges": edges, "notes": notes}


def file_card(file: SqlFile, kind: str) -> dict:
    title = PurePosixPath(file.path).stem if kind == "result" else file.makes
    card = {
        "type": kind, "title": title, "part": None, "lines": [], "steps": [],
        "file": file.path, "sql": file.sql, "problem": file.problem, "missing": [],
    }
    if not file.problem:
        graph = build_graph(file.sql, title)
        card["steps"] = [node for node in graph["nodes"].values() if node["type"] == "step"]
        card["missing"] = graph["missing"]
        card["columns"] = graph["nodes"]["result"]["columns"]
    return card
