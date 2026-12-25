from pathlib import Path

from graph import build_graph

REVENUE = Path(__file__).parent.parent / "examples" / "revenue.sql"


def test_revenue_flows_from_sources_to_the_table():
    graph = build_graph(REVENUE.read_text(), "revenue")
    assert graph["edges"] == [
        ["table:raw_orders", "step:1"],
        ["step:1", "step:2"],
        ["step:2", "step:3"],  # paid carries on into the join
        ["table:customers", "step:3"],
        ["step:3", "step:4"],
        ["step:4", "result"],
    ]
    assert graph["nodes"]["result"]["columns"] == ["region", "order_date", "revenue"]
    assert graph["nodes"]["table:customers"]["lines"] == [9]


def test_named_part_can_share_its_source_table_name():
    graph = build_graph("WITH t AS (SELECT * FROM t WHERE a = 1) SELECT * FROM t", "x")
    assert graph["edges"] == [["table:t", "step:1"], ["step:1", "result"]]


def test_create_table_as_is_read_like_its_select():
    graph = build_graph("CREATE TABLE big AS SELECT * FROM t WHERE a = 1", "big")
    assert graph["edges"] == [["table:t", "step:1"], ["step:1", "result"]]


def into(graph, title):
    """What feeds the step with this title, by name."""
    nodes = graph["nodes"]
    card = next(id for id, node in nodes.items() if node["title"] == title)
    return [nodes[a]["title"] for a, b in graph["edges"] if b == card]


def test_a_query_in_from_is_a_part():
    graph = build_graph("SELECT * FROM (SELECT * FROM a WHERE x = 1) s JOIN b ON s.id = b.id", "t")
    assert graph["nodes"]["step:1"]["part"] == "s"
    assert graph["nodes"]["step:2"]["detail"] == "b ON s.id = b.id"
    assert into(graph, "Inner join") == ["Filter", "b"]


def test_a_query_in_a_condition_feeds_that_filter():
    graph = build_graph("SELECT * FROM a WHERE EXISTS (SELECT 1 FROM b WHERE b.id = a.id LIMIT 1)", "t")
    assert graph["nodes"]["step:3"]["detail"] == "EXISTS(inner query 1)"
    assert into(graph, "t") == ["Filter"]
    assert graph["edges"][-3:] == [["table:a", "step:3"], ["step:2", "step:3"], ["step:3", "result"]]


def test_a_plain_inner_query_is_named_after_its_table():
    graph = build_graph("SELECT * FROM a WHERE id IN (SELECT id FROM b)", "t")
    assert graph["nodes"]["step:1"]["detail"] == "id IN (SELECT ... FROM b)"
    assert into(graph, "Filter") == ["a", "b"]


def test_a_query_in_a_column_is_a_look_up():
    graph = build_graph("SELECT (SELECT MAX(y) FROM b) AS top FROM a", "t")
    assert into(graph, "Look up") == ["a", "Total"]
    assert graph["nodes"]["step:2"]["changes"] == []


def test_names_only_count_where_they_are_defined():
    sql = "WITH x AS (SELECT * FROM a WHERE q = 1) SELECT * FROM x WHERE EXISTS (WITH x AS (SELECT * FROM b WHERE q = 2) SELECT * FROM x)"
    graph = build_graph(sql, "t")
    assert {node["part"] for node in graph["nodes"].values()} == {None, "x", "x (2)", "Final"}
    assert graph["edges"][-3:] == [["step:1", "step:3"], ["step:2", "step:3"], ["step:3", "result"]]


def test_a_recursive_part_does_not_read_a_table_with_its_own_name():
    graph = build_graph("WITH RECURSIVE r AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM r WHERE n < 5) SELECT * FROM r", "t")
    assert not any(node["type"] == "table" for node in graph["nodes"].values())
    assert into(graph, "Repeat") == ["r, query 1", "Filter"]


def test_what_the_chart_leaves_out_is_named():
    assert build_graph(REVENUE.read_text(), "revenue")["missing"] == []
    assert build_graph("INSERT INTO t SELECT * FROM a ON CONFLICT DO NOTHING", "t")["missing"] == ["ON CONFLICT"]
    assert build_graph("SELECT 1 FROM a ORDER BY (SELECT 1 FROM b)", "t")["missing"] == ["a query inside another query"]
