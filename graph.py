"""Turn SQL into the data behind the flow chart of how its table is made."""

from sqlglot import exp

from effects import explain
from rowtrace import find_parts, find_steps, full_name, line_of, read_query


def build_graph(sql: str, title: str) -> dict:
    """The flow chart as plain data: cards (nodes) and the arrows between them (edges)."""
    steps = find_steps(sql)
    nodes = {}  # id -> card
    edges = []
    last_card = {}  # name of a part -> id of the card its rows come out of

    def card_for(table: exp.Expression) -> str:
        """The card that a table's rows come from: an earlier part, or a source table."""
        name = full_name(table) if isinstance(table, exp.Table) else table.alias_or_name
        if name.lower() in last_card and not table.args.get("db"):
            return last_card[name.lower()]
        card = nodes.setdefault(
            f"table:{name.lower()}", {"type": "table", "title": name, "part": None, "lines": []}
        )
        if (line := line_of(table)) and line not in card["lines"]:
            card["lines"].append(line)
        return f"table:{name.lower()}"

    for name, query in find_parts(sql):
        source = query.args.get("from_")
        current = card_for(source.this) if source else None
        # find_steps lists a part's joins first, in the same order as they are here.
        joined = [join.this for join in query.args.get("joins") or []]

        for step in (s for s in steps if s.part == name):
            effect = explain(step.kind, step.detail)
            card = f"step:{step.order}"
            nodes[card] = {
                "type": "step",
                "title": step.kind,
                "detail": step.detail,
                "text": effect.text,
                "changes": effect.changes,
                "part": name,
                "lines": [step.line] if step.line else [],
            }
            if current:
                edges.append([current, card])
            if joined:
                edges.append([card_for(joined.pop(0)), card])
            current = card
        if current:
            last_card[name.lower()] = current

    # The last part is the final query, so its rows are the finished table.
    nodes["result"] = {
        "type": "result", "title": title, "columns": query.named_selects, "part": name, "lines": [],
    }
    if current:
        edges.append([current, "result"])
    return {"title": title, "sql": sql, "nodes": nodes, "edges": edges, "missing": find_missing(sql)}


# Parts of SQL that change the rows but don't have a step yet.
NOT_YET = {
    exp.SetOperation: "UNION, INTERSECT or EXCEPT",
    exp.Subquery: "a query inside another query",
    exp.Having: "HAVING",
    exp.Qualify: "QUALIFY",
    exp.Limit: "LIMIT",
}


def find_missing(sql: str) -> list[str]:
    """What the chart leaves out, so the page can say so instead of looking complete."""
    tree = read_query(sql)
    missing = [name for kind, name in NOT_YET.items() if tree.find(kind)]
    if any(select.args.get("distinct") for select in tree.find_all(exp.Select)):
        missing.append("SELECT DISTINCT")
    return missing
