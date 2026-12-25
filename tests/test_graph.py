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


def test_missing_parts_are_named():
    assert build_graph(REVENUE.read_text(), "revenue")["missing"] == []
    union = build_graph("SELECT 1 FROM a UNION SELECT DISTINCT 2 FROM b LIMIT 5", "u")
    assert union["missing"] == ["UNION, INTERSECT or EXCEPT", "LIMIT", "SELECT DISTINCT"]
