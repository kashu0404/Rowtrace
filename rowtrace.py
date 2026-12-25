"""List the steps that decide which rows end up in a SQL query's result."""

import sys
from dataclasses import dataclass
from pathlib import Path

import sqlglot
from sqlglot import exp

from effects import explain

ONE_QUERY = "Rowtrace reads files with one SELECT query, or one CREATE TABLE ... AS SELECT."


@dataclass
class Step:
    order: int
    part: str  # the named part of the query it belongs to, or "Final"
    kind: str  # "Filter", "Inner join", "Left join", "Cross join", "Group"...
    detail: str
    line: int | None


def find_steps(sql: str) -> list[Step]:
    """Return the steps in the order they happen: SQL joins first, then filters, then groups."""
    steps = []
    for name, query in find_parts(sql):
        found = find_joins(query) + find_filters(query) + find_groups(query)
        for kind, detail, line in found:
            steps.append(Step(len(steps) + 1, name, kind, detail, line))
    return steps


def find_parts(sql: str) -> list[tuple[str, exp.Expression]]:
    """Named parts (WITH paid AS ...) come first, then the final query."""
    tree = read_query(sql)
    return [(cte.alias, cte.this) for cte in tree.ctes] + [("Final", tree)]


def read_query(sql: str) -> exp.Query:
    """Parse one statement. For CREATE TABLE ... AS SELECT, return the SELECT."""
    tree = parse(sql)
    if isinstance(tree, (exp.Create, exp.Insert)):
        tree = tree.expression
    if isinstance(tree, exp.Subquery):  # CREATE TABLE x AS (SELECT ...)
        tree = tree.unnest()
    if not isinstance(tree, exp.Query):
        raise ValueError(ONE_QUERY)
    return tree


def parse(sql: str) -> exp.Expression:
    """The file's only statement."""
    # A comment after the last ; counts as an empty statement, so leave those out.
    found = [s for s in sqlglot.parse(sql, read="postgres") if s and not isinstance(s, exp.Semicolon)]
    if len(found) != 1:
        raise ValueError(ONE_QUERY)
    return found[0]


def full_name(table: exp.Table) -> str:
    """The table's name, with its schema if the SQL gives one: "raw.orders" or "orders"."""
    return f"{table.db}.{table.name}" if table.db else table.name


def find_filters(query: exp.Expression) -> list[tuple]:
    where = query.args.get("where")
    if where is None:
        return []
    # "a AND b AND c" is stored as nested pairs. flatten() gives a, b, c.
    # An OR stays whole, because neither side is a rule on its own.
    condition = where.this
    conditions = condition.flatten() if isinstance(condition, exp.And) else [condition]
    return [("Filter", c.sql(dialect="postgres"), line_of(c)) for c in conditions]


def find_joins(query: exp.Expression) -> list[tuple]:
    joins = query.args.get("joins") or []
    found = []

    for join in joins:
        side = join.args.get("side")
        on = join.args.get("on")
        using = join.args.get("using")

        kind = {
            "LEFT": "Left join",
            "RIGHT": "Right join",
            "FULL": "Full join",
        }.get(side, "Inner join")
        
        # CROSS JOIN b and "FROM a, b" have no condition, so every row meets every row.
        # (NATURAL joins have none written either, but match on shared column names.)
        if not side and not on and not using and not join.args.get("method"):
            kind = "Cross join"

        detail = join.this.sql(dialect="postgres")
        if on is not None:
            detail += f" ON {on.sql(dialect='postgres')}"
        elif using:
            detail += f" USING ({', '.join(c.sql(dialect='postgres') for c in using)})"

        found.append((kind, detail, line_of(join)))

    return found


def find_groups(query: exp.Expression) -> list[tuple]:
    groups = query.args.get("group")
    if groups is None:
        return []

    columns = groups.expressions
    detail = ", ".join(c.sql(dialect="postgres") for c in columns)

    return [("Group", detail, line_of(groups))]


def line_of(node: exp.Expression) -> int | None:
    """sqlglot keeps line numbers on names, so use the first line found inside."""
    lines = [n.meta["line"] for n in node.find_all(exp.Identifier) if "line" in n.meta]
    return min(lines, default=None)


if __name__ == "__main__":
    for step in find_steps(Path(sys.argv[1]).read_text()):
        print(f"{step.order}  {step.part:<8} {step.kind:<12} {step.detail}  (line {step.line})")
        print(f"   {explain(step.kind, step.detail).text}")
