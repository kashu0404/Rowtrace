"""Turn SQL into the data behind the flow chart of how its table is made."""

from dataclasses import dataclass

import sqlglot
from sqlglot import exp

import rowtrace
from effects import explain
from rowtrace import Step, full_name, line_between, line_of, parse, span_of, to_sql, whole_query

FINAL = "Final"  # the part that makes the finished table

SET_OPERATIONS = {exp.Union: "Union", exp.Intersect: "Intersect", exp.Except: "Except"}

# Parts of a query that change the rows but don't have a step yet.
NOT_YET = {
    "pivots": "PIVOT",
    "laterals": "LATERAL VIEW",
    "connect": "CONNECT BY",
    "prewhere": "PREWHERE",
    "sample": "SAMPLE",
}
INNER = "a query inside another query"


def build_graph(sql: str, title: str) -> dict:
    """The flow chart as plain data: cards (nodes) and the arrows between them (edges)."""
    return GraphBuilder(sql).build(title)


def find_steps(sql: str) -> list[Step]:
    """The steps in the order they happen: joins first, then filters, then groups."""
    nodes = build_graph(sql, "")["nodes"].items()
    found = [(int(id.removeprefix("step:")), node) for id, node in nodes if node["type"] == "step"]
    return [Step(i, n["part"], n["title"], n["detail"], next(iter(n["lines"]), None)) for i, n in found]


@dataclass(frozen=True)
class Scope:
    """What the names in WITH stand for at some point in the query."""

    cards: dict[str, str]  # lowercase name -> the card its rows come out of
    withs: tuple[exp.With, ...] = ()  # the WITHs themselves, outermost first


class GraphBuilder:
    """Follows the rows through a query, adding a card for each thing that happens to them.

    Methods that follow rows return the id of the card those rows come out of. Along the way,
    `row_queries` collects a query for each card that returns the rows at that point, so they
    can be counted when there's sample data.
    """

    def __init__(self, sql: str):
        self.sql = sql
        self.tokens = sqlglot.tokenize(sql, read="postgres")
        self.nodes = {}
        self.edges = []
        self.parts = {FINAL}
        self.missing = []
        self.steps = 0
        self.selects = 0
        self.inner_queries = 0
        self.row_queries = {}  # card -> SQL for DuckDB
        self.inner_cards = {}  # id() of the name standing in for an inner query -> its card

    def build(self, title: str) -> dict:
        statement = parse(self.sql)
        query = whole_query(statement)
        if query is None:
            raise ValueError("There's no SELECT query here, so there's nothing to draw.")
        selects = len(list(query.find_all(exp.Select)))
        columns = query.named_selects

        end = self.follow(query, FINAL, Scope({}))
        self.nodes["result"] = {"type": "result", "title": title, "columns": columns, "part": FINAL, "lines": []}
        self.edges.append([end, "result"])

        if statement.args.get("conflict"):
            self.missing.append("ON CONFLICT")
        if self.selects < selects:
            self.missing.append(INNER)
        return {
            "title": title, "sql": self.sql, "nodes": self.nodes, "edges": self.edges,
            "missing": list(dict.fromkeys(self.missing)),
        }

    # Following the rows

    def follow(self, query: exp.Expression, part: str, scope: Scope) -> str:
        scope = self.read_with(query, scope)
        original = query.copy()  # following the queries inside changes them
        original.set("with_", None)
        if isinstance(query, exp.Subquery):  # just brackets around a query
            card = self.follow(query.this, part, scope)
        elif isinstance(query, exp.SetOperation):
            card = self.follow_set_operation(query, part, scope)
        elif isinstance(query, exp.Select):
            card = self.follow_select(query, original, part, scope)
        else:
            card = self.add_made_rows(to_sql(query), query)
        if isinstance(query, exp.SetOperation):
            self.keep_rows(card, without(original, "limit", "offset", "order"), scope)

        for key, name in NOT_YET.items():
            if query.args.get(key):
                self.missing.append(name)
        return self.follow_limit(query, original, part, scope, card)

    def follow_new_part(self, query: exp.Expression, name: str, scope: Scope) -> str:
        return self.follow(query, self.new_part(name), scope)

    def read_with(self, query: exp.Expression, scope: Scope) -> Scope:
        """Follow each named part (WITH paid AS ...), and add it to the names in scope."""
        found = query.args.get("with_")
        if not found:
            return scope
        cards = dict(scope.cards)
        whole = found.copy()  # following the queries inside changes them
        for i, named in enumerate(found.expressions):
            name, inside = named.alias, named.this
            earlier = whole.copy()
            earlier.set("expressions", earlier.expressions[:i])
            scope_here = Scope(cards, (*scope.withs, earlier) if i else scope.withs)
            if not isinstance(inside, exp.Query):
                self.missing.append("a data change inside WITH")
                cards[name.lower()] = self.add_made_rows(name, named)
                continue
            part = self.new_part(name)
            repeats = found.recursive and any(t.name.lower() == name.lower() for t in inside.find_all(exp.Table))
            if repeats and isinstance(inside, exp.SetOperation):
                so_far = self.add_made_rows(f"{name} so far", None)
                inner_scope = Scope({**cards, name.lower(): so_far}, scope_here.withs)
                card = self.follow_set_operation(inside, part, inner_scope, repeats)
                self.keep_rows(card, exp.select("1").from_(exp.to_identifier(name)), Scope({}, (*scope.withs, whole)))
                cards[name.lower()] = card
            else:
                cards[name.lower()] = self.follow(inside, part, scope_here)
        return Scope(cards, (*scope.withs, whole))

    def follow_set_operation(self, query: exp.SetOperation, part: str, scope: Scope, repeats: bool = False) -> str:
        if repeats:
            scope = self.read_with(query, scope)
        every = not query.args.get("distinct")

        # a UNION b UNION c is stored as (a UNION b) UNION c. Show it as one step.
        queries = [query.expression]
        first = query
        while (
            type(first.this) is type(query)
            and first.this.args.get("distinct") == query.args.get("distinct")
            and not any(first.this.args.get(key) for key in ("with_", "limit", "offset"))
        ):
            first = first.this
            queries.insert(0, first.expression)
        queries.insert(0, first.this)

        left, right = span_of(first.this), span_of(first.expression)
        kind = SET_OPERATIONS[type(query)]
        line = line_between(self.tokens, {kind.upper()}, left[1] if left else -1, right[0] if right else float("inf"))
        prefix = "Query" if part == FINAL else f"{part}, query"
        cards = [self.follow_new_part(q, f"{prefix} {i}", scope) for i, q in enumerate(queries, 1)]
        kind = "Repeat" if repeats else f"{kind} all" if every else kind
        return self.add_step(part, kind, f"{len(cards)} queries", line, cards)

    def follow_select(self, query: exp.Select, original: exp.Select, part: str, scope: Scope) -> str:
        self.selects += 1
        card = None
        rows = exp.select("1")  # returns the rows at each point, and grows as we go
        if source := query.args.get("from_"):
            rows.set("from_", original.args["from_"].copy())
            card, _ = self.follow_table(source.this, part, scope)
        card = self.follow_joins(query, original, rows, part, scope, card)

        if where := query.args.get("where"):
            card = self.follow_conditions(where, original, rows, "Filter", part, scope, card)
        totals = rowtrace.find_totals(self.without_inner(query, scope))
        if group := query.args.get("group"):
            line = line_of(group)
            card = self.add_step(part, *rowtrace.describe_group(query), line, [card, *self.inner_in(group)])
            rows.set("group", original.args["group"].copy())
        elif totals:
            card = self.add_step(part, "Total", ", ".join(totals), line_of(query.expressions[0]), [card])
        # From here on, the columns matter too: GROUP BY 1 and DISTINCT both depend on them.
        lists = (exp.Explode, exp.Unnest, exp.ExplodingGenerateSeries)
        rows.set("expressions", [c.copy() for c in original.expressions if not c.find(*lists)] or [exp.Literal.number(1)])
        rows.set("windows", original.args.get("windows"))
        if group or totals:
            self.keep_rows(card, rows, scope)
        if having := query.args.get("having"):
            card = self.follow_conditions(having, original, rows, "Group filter", part, scope, card)
        if qualify := query.args.get("qualify"):
            card = self.follow_conditions(qualify, original, rows, "Filter", part, scope, card)

        for column in query.expressions:
            if inner := self.inner_in(column):
                card = self.add_step(part, "Look up", to_sql(column), line_of(column), [card, *inner])
                self.keep_rows(card, rows, scope)
            if column.find(*lists):
                card = self.add_step(part, "Unnest", to_sql(column), line_of(column), [card])
                rows.set("expressions", [c.copy() for c in original.expressions])
                self.keep_rows(card, rows, scope)
        if query.args.get("distinct"):
            names = span_of(*query.expressions, query.args.get("from_"))
            line = line_between(self.tokens, {"DISTINCT"}, -1, names[0] if names else float("inf"), last=True)
            card = self.add_step(part, *rowtrace.describe_distinct(query), line, [card])
            rows.set("distinct", original.args["distinct"].copy())
            self.keep_rows(card, rows, scope)
        if not card:
            card = self.add_made_rows(part if part != FINAL else "One row", query)
            self.keep_rows(card, rows, scope)
        return card

    def follow_joins(
        self, node: exp.Expression, original: exp.Expression, rows: exp.Select,
        part: str, scope: Scope, card: str | None,
    ) -> str | None:
        for i, join in enumerate(node.args.get("joins") or []):
            line = line_of(join)
            joined, name = self.follow_table(join.this, part, scope)
            if on := join.args.get("on"):
                self.follow_inner(on, scope)
            inner = self.inner_in(join.args.get("on"))
            card = self.add_step(part, *rowtrace.describe_join(join, name), line, [card, joined, *inner])
            rows.append("joins", original.args["joins"][i].copy())
            self.keep_rows(card, rows, scope)
        return card

    def follow_table(self, table: exp.Expression, part: str, scope: Scope) -> tuple[str, str]:
        """The card for something in FROM or JOIN, and what to call it."""
        original = table.copy()
        inside = table.this if isinstance(table, (exp.Subquery, exp.Lateral)) else None
        if isinstance(inside, exp.Subquery) and isinstance(table, exp.Lateral):
            inside = inside.this
        name = to_sql(table)

        if isinstance(inside, exp.Query):
            name = table.alias or self.next_inner_name()
            # LIMIT and WITH can sit on the brackets, so follow those and not just what's inside.
            query = table if isinstance(table, exp.Subquery) else inside
            card = self.follow_new_part(query, name, scope)
        elif isinstance(inside, exp.Table):  # FROM (a JOIN b ON ...)
            card, _ = self.follow_table(inside, part, scope)
        elif isinstance(table, exp.Table) and isinstance(table.this, exp.Identifier):
            card = None if table.db else scope.cards.get(table.name.lower())
            card = card or self.add_table(table)
        else:  # a function like generate_series(1, 10), or VALUES
            card = self.add_made_rows(table.alias or name, table)
            self.keep_rows(card, exp.select("1").from_(without(original, "joins")), scope)

        rows = exp.select("1").from_(without(original, "joins"))
        card = self.follow_joins(table, original, rows, part, scope, card)
        if sample := table.args.get("sample"):
            card = self.add_step(part, "Sample", to_sql(sample).strip(), line_of(table), [card])
        if table.args.get("pivots") and not isinstance(inside, exp.Query):
            self.missing.append(NOT_YET["pivots"])
        return card, name

    def follow_conditions(
        self, clause: exp.Expression, original: exp.Select, rows: exp.Select,
        kind: str, part: str, scope: Scope, card: str | None,
    ) -> str:
        self.follow_inner(clause, scope)
        key = clause.key  # "where", "having" or "qualify"
        as_written = [c.copy() for c in rowtrace.split_conditions(original.args[key])]
        for i, condition in enumerate(rowtrace.split_conditions(clause), 1):
            card = self.add_step(part, kind, to_sql(condition), line_of(condition), [card, *self.inner_in(condition)])
            rows.set(key, type(clause)(this=exp.and_(*as_written[:i])))
            self.keep_rows(card, rows, scope)
        return card

    def follow_limit(self, query: exp.Query, original: exp.Query, part: str, scope: Scope, card: str) -> str:
        limit, offset, order = (query.args.get(key) for key in ("limit", "offset", "order"))
        if not limit and not offset:
            return card
        if order:
            self.follow_inner(order, scope)
        inner = self.inner_in(order)
        others = [value for key, value in query.args.items() if key not in ("limit", "offset", "with_")]
        nodes = [n for value in others for n in (value if isinstance(value, list) else [value])]
        names = span_of(*(n for n in nodes if isinstance(n, exp.Expression)))
        after = names[1] if names else -1
        if offset:
            line = line_between(self.tokens, {"OFFSET"}, after, float("inf"))
            card = self.add_step(part, "Skip", rowtrace.rows(offset.expression), line, [card, *inner])
            self.keep_rows(card, without(original, "limit"), scope)
        if limit and (step := rowtrace.describe_limit(query)):
            line = line_between(self.tokens, {"LIMIT", "FETCH"}, after, float("inf"))
            card = self.add_step(part, *step, line, [card, *inner])
            self.keep_rows(card, original, scope)
        return card

    # Queries inside a condition or a column, like WHERE id IN (SELECT ...)

    def follow_inner(self, node: exp.Expression, scope: Scope) -> None:
        """Follow each query inside, and put a short name in its place so the step stays readable."""
        found = list(node.walk(prune=lambda n: isinstance(n, exp.Query)))
        for query in [n for n in found if isinstance(n, exp.Query)]:
            name = self.next_inner_name()
            line, span = line_of(query), span_of(query)
            card = self.follow_new_part(query, name, scope)
            short = self.short_name(name, card)
            if short.startswith("SELECT") and not isinstance(query.parent, (exp.Exists, exp.Any, exp.All)):
                short = f"({short})"  # those three bring their own brackets
            stand_in = exp.Identifier(this=short, quoted=False)
            if span:
                stand_in.meta.update(line=line, start=span[0], end=span[1])
            self.inner_cards[id(stand_in)] = (stand_in, card)
            query.replace(stand_in)

    def short_name(self, name: str, card: str) -> str:
        node = self.nodes[card]
        if node["part"] == name:
            return name.lower()
        # It has no steps of its own, so there's no such part on the chart. Name what it reads instead.
        self.inner_queries -= 1
        self.parts.discard(name)
        return f"SELECT ... FROM {node['part'] or node['title']}" if node["type"] != "made" else "SELECT ..."

    def without_inner(self, query: exp.Select, scope: Scope) -> exp.Select:
        """Follow the queries inside everything that comes after WHERE."""
        for node in [query.args.get("group"), query.args.get("having"), *query.expressions]:
            if node:
                if isinstance(node, exp.Subquery):  # a column that is just (SELECT ...)
                    node = node.replace(exp.Paren(this=node.copy()))
                self.follow_inner(node, scope)
        return query

    def inner_in(self, node: exp.Expression | None) -> list[str]:
        if node is None:
            return []
        return [self.inner_cards[id(n)][1] for n in node.find_all(exp.Identifier) if id(n) in self.inner_cards]

    # Adding cards

    def keep_rows(self, card: str, query: exp.Expression, scope: Scope) -> None:
        """Remember a query that returns the rows coming out of this card."""
        query = query.copy()
        if not isinstance(query, exp.Subquery):
            query = exp.Subquery(this=query)
        query.set("alias", None)
        for named in reversed(scope.withs):
            select = exp.select("*").from_(query)
            select.set("with_", named.copy())
            query = exp.Subquery(this=select)
        self.row_queries[card] = query.sql(dialect="duckdb", comments=False)

    def new_part(self, name: str) -> str:
        """Two parts can share a name in different places, but the chart needs to tell them apart."""
        part, count = name, 2
        while part in self.parts:
            part, count = f"{name} ({count})", count + 1
        self.parts.add(part)
        return part

    def next_inner_name(self) -> str:
        self.inner_queries += 1
        return f"Inner query {self.inner_queries}"

    def add_step(self, part: str, kind: str, detail: str, line: int | None, inputs: list[str | None]) -> str:
        self.steps += 1
        card = f"step:{self.steps}"
        effect = explain(kind, detail)
        self.nodes[card] = {
            "type": "step", "title": kind, "detail": detail, "text": effect.text,
            "changes": effect.changes, "part": part, "lines": [line] if line else [],
        }
        self.edges += [[source, card] for source in dict.fromkeys(inputs) if source]
        return card

    def add_table(self, table: exp.Table) -> str:
        name = full_name(table)
        card = f"table:{name.lower()}"
        node = self.nodes.setdefault(card, {"type": "table", "title": name, "part": None, "lines": []})
        if (line := line_of(table)) and line not in node["lines"]:
            node["lines"].append(line)
        return card

    def add_made_rows(self, title: str, node: exp.Expression | None) -> str:
        """Rows that don't come from a table, like VALUES (1, 2)."""
        card = f"made:{len(self.nodes)}"
        line = line_of(node) if node else None
        self.nodes[card] = {"type": "made", "title": title, "part": None, "lines": [line] if line else []}
        return card


def without(query: exp.Expression, *keys: str) -> exp.Expression:
    query = query.copy()
    for key in keys:
        query.set(key, None)
    return query
