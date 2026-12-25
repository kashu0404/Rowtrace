"""Follow a table back through the files it's built from, to where its data starts."""

import re
from collections import Counter
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import PurePosixPath

from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.scope import traverse_scope

from graph import build_graph
from rowtrace import find_query, full_name, parse, split_statements, whole_query

NO_QUERY = "There's no SELECT query in this file, so there's nothing to draw."

# A statement that makes a table, for when the rest of it can't be read.
MAKES = re.compile(
    r'\s*(?:create\b[^(;]*?\b(?:table|view)|insert\s+into)\s+(?:if\s+not\s+exists\s+)?([\w."]+)', re.IGNORECASE
)
CHANGES = {exp.Update: "UPDATE", exp.Delete: "DELETE", exp.Merge: "MERGE"}


@dataclass(frozen=True)
class SqlTable:
    """One table, and the statement that makes it."""

    id: str  # the file's path, plus the table's name if the file makes several
    file: str
    makes: str  # the table's name, like "revenue" or "marts.revenue"
    sql: str
    first_line: int = 1  # where the statement starts in the file
    reads: dict[str, str] = field(default_factory=dict)  # lowercase name -> the name as written
    problem: str = ""  # why it can't be read
    temporary: bool = False
    changed_by: tuple[str, ...] = ()  # other statements in the file that change it, like DELETE


@lru_cache(maxsize=None)  # reading SQL is slow, so only do it again when a file changes
def read_file(path: str, sql: str) -> list[SqlTable]:
    """The tables a file makes. A file with one SELECT makes a table with the file's name."""
    stem = PurePosixPath(path).stem
    try:
        statements = split_statements(sql)
    except SqlglotError as error:
        return [SqlTable(path, path, stem, sql, problem=describe(error))]

    tables, changes = [], []
    for first_line, text in statements:
        table = SqlTable(path, path, stem, text, first_line)
        try:
            statement = parse(text)
            for kind, word in CHANGES.items():
                if isinstance(statement, kind) and (target := statement.find(exp.Table)):
                    changes.append((full_name(target).lower(), word))
            query = find_query(statement)
            if query is None:
                continue  # it doesn't make a table from a query, like DROP TABLE or SET
            build_graph(text, "")  # so a problem shows up here
            into = query.args.get("into")
            if into or statement is not query:
                target = into.this if into else statement.find(exp.Table)
                is_temporary = bool(statement.find(exp.TemporaryProperty)) or bool(into and into.args.get("temporary"))
                table = replace(table, makes=full_name(target) if target else stem, temporary=is_temporary)
            tables.append(replace(table, reads=find_reads(whole_query(statement))))
        except (SqlglotError, ValueError, RecursionError) as error:
            if re.search(r"\bselect\b", text, re.IGNORECASE):
                named = MAKES.match(text)
                makes = named[1].replace('"', "") if named else stem
                tables.append(replace(table, makes=makes, problem=describe(error, first_line)))

    if not tables:
        return [SqlTable(path, path, stem, sql, problem=NO_QUERY)]
    seen = Counter()
    for i, table in enumerate(tables):
        name = table.makes.lower()
        seen[name] += 1
        table = replace(table, changed_by=tuple(dict.fromkeys(word for changed, word in changes if changed == name)))
        if len(tables) > 1:
            again = f":{seen[name]}" if seen[name] > 1 else ""
            table = replace(table, id=f"{path}:{table.makes}{again}")
        tables[i] = table
    return tables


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


def describe(error: Exception, first_line: int = 1) -> str:
    """sqlglot's own messages are written for a terminal, so say it more simply."""
    problems = getattr(error, "errors", None)
    line = problems[0].get("line") if problems else None
    where = f" near line {line + first_line - 1}" if line else ""
    return f"Rowtrace couldn't read this file{where}. It expects Postgres-style SQL."


def find_makers(name: str, reader: SqlTable, tables: list[SqlTable]) -> list[SqlTable]:
    """What could make the table with this name. More than one means the name alone can't settle it."""
    schema, _, name_only = name.lower().rpartition(".")
    found, exact = [], []
    for table in tables:
        its_schema, _, its_name = table.makes.lower().rpartition(".")
        if table.id == reader.id or its_name != name_only:
            continue
        if schema and its_schema and schema != its_schema:
            continue
        if table.temporary and table.file != reader.file:
            continue
        # orders.sql often cleans up raw.orders, so it can't be what makes raw.orders.
        if schema and not its_schema and name.lower() in table.reads:
            continue
        found.append(table)
        # A file that doesn't name a schema may sit in a folder that does, like raw/orders.sql.
        if schema and schema in (its_schema, PurePosixPath(table.file).parent.name.lower()):
            exact.append(table)
    found = exact or found
    found = [table for table in found if table.file == reader.file] or found  # its own file knows best
    return [table for table in found if not table.problem] or found


def pick_examples(tables: list[SqlTable], most: int = 4) -> list[str]:
    """Good tables to look at first: the ones that read the most tables made here."""
    def last_word(name: str) -> str:
        return name.lower().rpartition(".")[2]

    made = {last_word(table.makes) for table in tables}

    def score(table: SqlTable) -> tuple[int, int]:
        reads = {last_word(name) for name in table.reads}
        return len(reads & made - {last_word(table.makes)}), len(reads)

    readable = [table for table in tables if not table.problem]
    return [table.id for table in sorted(readable, key=score, reverse=True)[:most]]


def build_table(table: SqlTable, tables: list[SqlTable]) -> dict:
    """Everything the page shows about one table."""
    graph = build_graph(table.sql, table.makes)
    for card, node in graph["nodes"].items():
        if node["type"] == "table":
            name = table.reads.get(card.removeprefix("table:"))
            node["makers"] = [maker.id for maker in find_makers(name, table, tables)] if name else []
    return {
        **graph,
        "missing": graph["missing"] + other_changes(table),
        "first_line": table.first_line,
        "trace": build_trace(table, tables),
    }


def other_changes(table: SqlTable) -> list[str]:
    return [f"{word} on this table, in another statement" for word in table.changed_by]


def build_trace(start: SqlTable, tables: list[SqlTable]) -> dict:
    """The flow chart across files: one card per table that's made here, and one per table that isn't."""
    nodes = {}
    edges = []
    loops = []
    path = []  # the tables between the finished one and the one being looked at

    def visit(table: SqlTable) -> str:
        card = "result" if table is start else f"file:{table.id}"
        if card in nodes:
            return card
        path.append(table)
        for key, name in table.reads.items():
            makers = find_makers(name, table, tables)
            if len(makers) == 1 and makers[0] in path:
                # Following it again would never end, so stop here and say so.
                loops.append(f"{makers[0].id} and {table.id}")
                continue
            if len(makers) == 1:
                source = visit(makers[0])
            else:
                source = f"table:{key}"
                nodes[source] = {
                    "type": "table", "title": name, "part": None, "lines": [],
                    "makers": [maker.id for maker in makers],
                }
            if [source, card] not in edges:
                edges.append([source, card])
        path.pop()
        nodes[card] = table_card(table, "result" if table is start else "file")
        return card

    visit(start)
    notes = [f"{loop} depend on each other, so the chart leaves out the link that closes the loop." for loop in loops]
    unread = list(dict.fromkeys(t.file for t in tables if t.problem and f"file:{t.id}" not in nodes))
    if unread:
        more = f" and {len(unread) - 3} more" if len(unread) > 3 else ""
        notes.append(f"A link could be missing, because Rowtrace can't read all of {', '.join(unread[:3])}{more}.")
    return {"nodes": nodes, "edges": edges, "notes": notes}


def table_card(table: SqlTable, kind: str) -> dict:
    card = {
        "type": kind, "title": table.makes, "part": None, "lines": [], "steps": [], "table": table.id,
        "sql": table.sql, "first_line": table.first_line, "problem": table.problem, "missing": [],
    }
    if not table.problem:
        graph = build_graph(table.sql, table.makes)
        card["steps"] = [node for node in graph["nodes"].values() if node["type"] == "step"]
        card["missing"] = graph["missing"] + other_changes(table)
        card["columns"] = graph["nodes"]["result"]["columns"]
    return card
