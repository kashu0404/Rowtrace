"""Read SQL: split a file into statements, and find the steps in one query."""

import sys
from dataclasses import dataclass
from pathlib import Path

import sqlglot
from sqlglot import exp
from sqlglot.tokens import Token, TokenType


@dataclass
class Step:
    order: int
    part: str  # the named part of the query it belongs to, or "Final"
    kind: str  # "Filter", "Inner join", "Left join", "Cross join", "Group"...
    detail: str
    line: int | None


def split_statements(sql: str) -> list[tuple[int, str]]:
    """Each statement in a file, with the line it starts on."""
    found = []
    start = 0
    has_code = False
    for token in [*sqlglot.tokenize(sql, read="postgres"), None]:
        if token and token.token_type != TokenType.SEMICOLON:
            has_code = True
            continue
        end = token.start if token else len(sql)
        text = sql[start:end]
        blank = len(text) - len(text.lstrip())
        if has_code:  # a comment after the last ; isn't a statement
            found.append((sql.count("\n", 0, start + blank) + 1, text.strip()))
        start = end + 1
        has_code = False
    return found


def parse(sql: str) -> exp.Expression:
    return sqlglot.parse_one(sql, read="postgres")


def find_query(statement: exp.Expression) -> exp.Query | None:
    """The query inside SELECT, CREATE TABLE ... AS, CREATE VIEW ... AS or INSERT INTO."""
    if isinstance(statement, exp.Create) and statement.kind not in ("TABLE", "VIEW"):
        return None
    if isinstance(statement, (exp.Create, exp.Insert)):
        statement = statement.expression
    return statement if isinstance(statement, exp.Query) else None


def whole_query(statement: exp.Expression) -> exp.Query | None:
    """A copy of the query on its own, without the CREATE or INSERT around it."""
    query = find_query(statement)
    if query is None:
        return None
    named = statement.args.get("with_") if query is not statement else None
    query = query.copy()
    query.set("into", None)
    if named:  # WITH a AS (...) INSERT INTO b SELECT ... keeps its WITH at the front
        query.set("with_", named.copy())
    return query


def full_name(table: exp.Table) -> str:
    """The table's name, with its schema if the SQL gives one: "raw.orders" or "orders"."""
    return f"{table.db}.{table.name}" if table.db else table.name


def to_sql(node: exp.Expression) -> str:
    return node.sql(dialect="postgres", comments=False)


# What follows describes one step each, as (kind, detail).


def describe_join(join: exp.Join, table: str) -> tuple[str, str]:
    side, on, using = join.side, join.args.get("on"), join.args.get("using")
    if join.kind in ("SEMI", "ANTI"):
        kind = f"{join.kind.capitalize()} join"
    elif side in ("LEFT", "RIGHT", "FULL"):
        kind = f"{side.capitalize()} join"
    # CROSS JOIN b and "FROM a, b" have no condition, so every row meets every row.
    # (NATURAL joins have none written either, but match on shared column names.)
    elif not on and not using and not join.args.get("method"):
        kind = "Cross join"
    else:
        kind = "Inner join"

    if on is not None:
        return kind, f"{table} ON {to_sql(on)}"
    if using:
        return kind, f"{table} USING ({', '.join(map(to_sql, using))})"
    return kind, table


def split_conditions(where: exp.Expression) -> list[exp.Expression]:
    # "a AND b AND c" is stored as nested pairs. flatten() gives a, b, c.
    # An OR stays whole, because neither side is a rule on its own.
    condition = where.this
    return list(condition.flatten()) if isinstance(condition, exp.And) else [condition]


def describe_group(query: exp.Select) -> tuple[str, str]:
    group = query.args["group"]
    for number in group.expressions:
        # GROUP BY 1 means the first column in the SELECT, so say which one that is.
        if number.is_int and 0 < int(number.name) <= len(query.expressions):
            number.replace(query.expressions[int(number.name) - 1].unalias().copy())
    has_subtotals = group.find(exp.Rollup, exp.Cube, exp.GroupingSets)
    kind = "Group with subtotals" if has_subtotals else "Group"
    return kind, to_sql(group).removeprefix("GROUP BY").strip()


def find_totals(query: exp.Select) -> list[str]:
    """Sums, counts and so on that work on groups of rows, rather than next to each row (OVER)."""
    places = [*query.expressions, query.args.get("having")]
    found = [f for place in places if place for f in place.find_all(exp.AggFunc) if not is_window(f)]
    return list(dict.fromkeys(map(to_sql, found)))


def is_window(function: exp.Expression) -> bool:
    node = function
    while isinstance(node.parent, (exp.Filter, exp.WithinGroup, exp.IgnoreNulls, exp.RespectNulls)):
        node = node.parent
    return isinstance(node.parent, exp.Window) and node.parent.this is node


def describe_distinct(query: exp.Select) -> tuple[str, str]:
    on = query.args["distinct"].args.get("on")
    if not on:
        return "Distinct", "whole rows"
    return "Distinct on", ", ".join(map(to_sql, on.expressions)) + sorted_by(query)


def describe_limit(query: exp.Query) -> tuple[str, str] | None:
    limit = query.args["limit"]
    if isinstance(limit, exp.Fetch):
        options = limit.args.get("limit_options")
        count = limit.args.get("count") or exp.Literal.number(1)
        unit = "% of the rows" if options and options.args.get("percent") else None
        ties = " and any that tie with the last" if options and options.args.get("with_ties") else ""
    else:
        count, unit, ties = limit.expression, None, ""
    if isinstance(count, exp.Null) or to_sql(count).upper() == "ALL":
        return None  # LIMIT ALL keeps everything
    return "Limit", (f"{to_sql(count)}{unit}" if unit else rows(count)) + ties + sorted_by(query)


def rows(count: exp.Expression) -> str:
    text = to_sql(count)
    return f"{text} row" if text == "1" else f"{text} rows"


def sorted_by(query: exp.Query) -> str:
    order = query.args.get("order")
    return f", sorted by {', '.join(map(to_sql, order.expressions))}" if order else ""


def line_of(node: exp.Expression) -> int | None:
    """sqlglot keeps line numbers on names, so use the first line found inside."""
    lines = [n.meta["line"] for n in node.find_all(exp.Identifier) if "line" in n.meta]
    return min(lines, default=None)


def span_of(*nodes: exp.Expression | None) -> tuple[int, int] | None:
    """Where the first name in some SQL starts, and where the last one ends."""
    names = [n.meta for node in nodes if node for n in node.find_all(exp.Identifier) if "start" in n.meta]
    return (min(m["start"] for m in names), max(m["end"] for m in names)) if names else None


def line_between(tokens: list[Token], words: set[str], after: int, before: float, last: bool = False) -> int | None:
    """The line of a keyword like LIMIT, which sqlglot doesn't keep."""
    lines = [t.line for t in tokens if after < t.start < before and t.text.upper() in words]
    return lines[-1 if last else 0] if lines else None


if __name__ == "__main__":
    from graph import explain, find_steps

    for step in find_steps(Path(sys.argv[1]).read_text()):
        print(f"{step.order}  {step.part:<8} {step.kind:<12} {step.detail}  (line {step.line})")
        print(f"   {explain(step.kind, step.detail).text}")
