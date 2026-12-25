"""Count the rows at each step, by running the SQL on sample data with DuckDB.

Sample data is one CSV or Parquet file for each source table, named after it: raw_orders.csv.
"""

import threading
import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import duckdb

from graph import GraphBuilder
from lineage import SqlTable, find_makers
from rowtrace import parse, whole_query

ENDINGS = (".csv", ".csv.gz", ".tsv", ".parquet")
SECONDS = {"count": 2, "build": 10}  # give up on one query after this long
TOTAL_SECONDS = 15  # and on the whole table after this long
MOST_BYTES = 200_000_000


@dataclass(frozen=True)
class DataFile:
    path: Path
    name: str  # the table it holds, like "raw_orders" or "raw.orders"
    version: tuple[int, int]  # changes when the file does


def find_data(paths: list[Path]) -> list[DataFile]:
    found = []
    for path in paths:
        ending = next((e for e in ENDINGS if path.name.lower().endswith(e)), None)
        if ending and path.is_file():
            stats = path.stat()
            found.append(DataFile(path, path.name[: -len(ending)].lower(), (stats.st_mtime_ns, stats.st_size)))
    return found


saved: dict[tuple, dict] = {}  # so going back to a table doesn't run everything again


def count_rows(table: SqlTable, tables: list[SqlTable], data: list[DataFile]) -> dict:
    """How many rows come out of each card: `cards` for the table's own chart, `trace` for the one across files."""
    key = (table.id, tuple((t.id, t.sql) for t in tables), tuple(data))
    if key not in saved:
        if len(saved) > 100:
            saved.clear()
        # No temp_directory, so nothing is written to disk. A query that needs more memory just isn't counted.
        with duckdb.connect(config={"memory_limit": "1GB", "temp_directory": ""}) as connection:
            saved[key] = Counter(connection, tables, data).count(table)
    return saved[key]


class Counter:
    """Makes each table from the sample data, starting with the ones that the others read."""

    def __init__(self, connection: duckdb.DuckDBPyConnection, tables: list[SqlTable], data: list[DataFile]):
        self.connection = connection
        self.tables = tables
        self.data = data
        self.trace = {}  # card in the chart across files -> rows
        self.made = {}  # table id or data file -> the name of its copy in the database, or None if there isn't one
        self.no_data = []
        self.failed = []
        self.stop_at = time.monotonic() + TOTAL_SECONDS

    def count(self, table: SqlTable) -> dict:
        self.connection.execute("CREATE SCHEMA store")
        self.load_data(table)
        # The SQL can't touch anything on the computer from here on.
        self.connection.execute("SET enable_external_access = false")

        workspace = self.open_workspace(table, [])
        cards = {}
        for name, copy in workspace.items():
            if copy:
                cards[f"table:{name}"] = self.size_of(copy)
        builder = GraphBuilder(table.sql)
        builder.build(table.makes)
        for card, query in builder.row_queries.items():
            rows = pair_up(card, builder, cards)
            cards[card] = self.run(f"SELECT COUNT(*) FROM {query}", "count") if rows is None else rows
        result = self.make(table)
        cards["result"] = self.trace["result"] = self.size_of(result) if result else None
        known = {card: rows for card, rows in cards.items() if rows is not None}
        return {
            "cards": known,
            "trace": {card: rows for card, rows in self.trace.items() if rows is not None},
            "notes": self.notes(has_rows=bool(known)),
        }

    def notes(self, has_rows: bool) -> list[str]:
        missing = list(dict.fromkeys(self.no_data))
        if not has_rows and missing:
            return [f"To see row counts, add a CSV or Parquet file for each source table, like {missing[0]}.csv."]
        notes = [f"There's no sample data for {', '.join(missing)}, so some row counts are missing."] if missing else []
        return notes + list(dict.fromkeys(self.failed))

    # Getting the data in

    def load_data(self, start: SqlTable) -> None:
        """Load the data files for everything the table is built on, before file access is turned off."""
        waiting, seen = [start], set()
        while waiting:
            table = waiting.pop()
            if table.id in seen:
                continue
            seen.add(table.id)
            for name in table.reads.values():
                waiting += find_makers(name, table, self.tables)
                if file := self.find_file(name):
                    self.load(file)

    def find_file(self, name: str) -> DataFile | None:
        """raw.orders can be in raw.orders.csv, raw/orders.csv or orders.csv."""
        schema, _, last = name.lower().rpartition(".")
        exact = [f for f in self.data if f.name == name.lower()]
        in_folder = [f for f in self.data if schema and f.name == last and f.path.parent.name.lower() == schema]
        loose = [f for f in self.data if f.name.rpartition(".")[2] == last]
        for found in (exact, in_folder, loose):
            if len(found) == 1:
                return found[0]
        return None

    def load(self, file: DataFile) -> None:
        if file in self.made:
            return
        if file.version[1] > MOST_BYTES:
            self.failed.append(f"{file.path.name} is over 200 MB. Use a smaller sample to see row counts.")
            self.made[file] = None
            return
        copy = f"memory.store.data{len(self.made)}"
        read = "read_parquet" if file.path.suffix.lower() == ".parquet" else "read_csv"
        path = str(file.path).replace("'", "''")
        try:
            self.connection.execute(f"CREATE TABLE {copy} AS SELECT * FROM {read}('{path}')")
        except duckdb.Error as error:
            self.failed.append(f"{file.path.name} couldn't be read: {first_line(error)}")
            copy = None
        self.made[file] = copy

    # Making the tables

    def open_workspace(self, table: SqlTable, path: list[SqlTable]) -> dict[str, str | None]:
        """A database where each table that the SQL reads goes by the name the SQL uses."""
        found = {name: self.find_copy(name, table, [*path, table]) for name in table.reads}
        self.use_workspace(table, found)
        return found

    def use_workspace(self, table: SqlTable, found: dict[str, str | None]) -> None:
        workspace = f"w{self.tables.index(table)}"
        self.connection.execute(f"ATTACH IF NOT EXISTS ':memory:' AS {workspace}")
        self.connection.execute(f"USE {workspace}")
        for name, copy in found.items():
            if copy:
                schema, _, last = name.rpartition(".")
                schema = schema or "main"
                self.connection.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
                self.connection.execute(f'CREATE OR REPLACE VIEW "{schema}"."{last}" AS SELECT * FROM {copy}')

    def find_copy(self, name: str, reader: SqlTable, path: list[SqlTable]) -> str | None:
        makers = find_makers(reader.reads[name], reader, self.tables)
        if len(makers) == 1 and makers[0] not in path:
            if copy := self.make(makers[0], path):
                self.trace[f"file:{makers[0].id}"] = self.size_of(copy)
                return copy
        file = self.find_file(name)
        copy = self.made.get(file) if file else None
        if copy and not makers:
            self.trace[f"table:{name}"] = self.size_of(copy)
        if not copy and not makers:
            self.no_data.append(reader.reads[name])
        return copy

    def make(self, table: SqlTable, path: list[SqlTable] = []) -> str | None:
        if table.id in self.made:
            return self.made[table.id]
        self.made[table.id] = None
        if table.problem:
            return None
        found = self.open_workspace(table, path)
        if all(found.values()):
            copy = f"memory.store.made{len(self.made)}"
            query = whole_query(parse(table.sql)).sql(dialect="duckdb", comments=False)
            if self.run(f"CREATE TABLE {copy} AS {query}", "build", table) is not None:
                self.made[table.id] = copy
        return self.made[table.id]

    def size_of(self, copy: str) -> int:
        return self.connection.execute(f"SELECT COUNT(*) FROM {copy}").fetchone()[0]

    def run(self, sql: str, kind: str, table: SqlTable | None = None) -> int | None:
        """The number a query gives, or None if it can't run or takes too long."""
        if time.monotonic() > self.stop_at:
            self.failed.append("Counting took too long, so some row counts are missing. A smaller sample would help.")
            return None
        timer = threading.Timer(SECONDS[kind], self.connection.interrupt)
        timer.start()
        try:
            return self.connection.execute(sql).fetchone()[0]
        except duckdb.Error as error:
            # A step inside a condition often can't run alone, because it uses the row outside it.
            if table:
                self.failed.append(f"{table.makes} couldn't be made from the sample data: {first_line(error)}")
            return None
        finally:
            timer.cancel()


def pair_up(card: str, builder: GraphBuilder, cards: dict[str, int | None]) -> int | None:
    """A cross join pairs every row with every row, so multiply. Really making those pairs could take forever."""
    if builder.nodes[card]["title"] != "Cross join":
        return None
    inputs = [source for source, target in builder.edges if target == card]
    if any(cards.get(source) is None or builder.nodes[source]["type"] == "made" for source in inputs):
        return None
    left, right = inputs[0], inputs[-1]  # the same card when a table is joined to itself
    return cards[left] * cards[right]


def first_line(error: Exception) -> str:
    return str(error).strip().split("\n")[0]
