from pathlib import Path

from graph import find_steps
from rowtrace import Step, split_statements

REVENUE = Path(__file__).parent.parent / "examples" / "revenue.sql"


def test_filters_in_revenue():
    filters = [s for s in find_steps(REVENUE.read_text()) if s.kind == "Filter"]
    assert filters == [
        Step(1, "paid", "Filter", "status = 'paid'", 4),
        Step(2, "paid", "Filter", "is_test = FALSE", 5),
    ]


def test_or_stays_one_filter():
    steps = find_steps("SELECT id FROM t WHERE a = 1 OR b = 2")
    assert [s.detail for s in steps] == ["a = 1 OR b = 2"]


def test_no_filter():
    assert find_steps("SELECT id FROM t") == []


def test_join_in_revenue():
    joins = [s for s in find_steps(REVENUE.read_text()) if "join" in s.kind]
    detail = "customers AS c ON p.customer_id = c.customer_id"
    assert joins == [Step(3, "Final", "Inner join", detail, 9)]


def test_group_in_revenue():
    groups = [s for s in find_steps(REVENUE.read_text()) if s.kind == "Group"]
    assert groups == [Step(4, "Final", "Group", "c.region, p.order_date", 10)]


def test_left_join():
    steps = find_steps("SELECT 1 FROM a LEFT JOIN b ON a.x = b.x")
    assert steps == [Step(1, "Final", "Left join", "b ON a.x = b.x", 1)]


def test_using_keeps_its_columns():
    steps = find_steps("SELECT 1 FROM a JOIN b USING (x, y)")
    assert steps == [Step(1, "Final", "Inner join", "b USING (x, y)", 1)]


def test_joins_without_a_condition_are_cross_joins():
    for sql in ("SELECT 1 FROM a CROSS JOIN b", "SELECT 1 FROM a, b"):
        assert find_steps(sql) == [Step(1, "Final", "Cross join", "b", 1)]


def test_joins_come_before_filters():
    steps = find_steps("SELECT 1 FROM a JOIN b ON a.x = b.x WHERE b.y = 1")
    assert [s.kind for s in steps] == ["Inner join", "Filter"]


def test_a_file_is_split_into_statements():
    sql = "-- a; b\nSELECT ';' AS x;\n\nSELECT 2;\n-- done"
    assert split_statements(sql) == [(1, "-- a; b\nSELECT ';' AS x"), (4, "SELECT 2")]


def steps(sql):
    return [(s.part, s.kind, s.detail, s.line) for s in find_steps(sql)]


def test_steps_after_grouping():
    sql = """SELECT DISTINCT region, SUM(x)
FROM t
GROUP BY 1
HAVING SUM(x) > 5
ORDER BY region
OFFSET 2
LIMIT 10"""
    assert steps(sql) == [
        ("Final", "Group", "region", None),
        ("Final", "Group filter", "SUM(x) > 5", 4),
        ("Final", "Distinct", "whole rows", 1),
        ("Final", "Skip", "2 rows", 6),
        ("Final", "Limit", "10 rows, sorted by region", 7),
    ]


def test_a_total_with_no_group_merges_everything():
    assert steps("SELECT SUM(x), COUNT(*) FROM t") == [("Final", "Total", "SUM(x), COUNT(*)", 1)]


def test_a_window_function_is_not_a_total():
    assert steps("SELECT SUM(x) OVER (PARTITION BY y), ROW_NUMBER() OVER () FROM t") == []
    assert steps("SELECT SUM(SUM(x)) OVER () FROM t") == [("Final", "Total", "SUM(x)", 1)]


def test_union_has_a_part_for_each_query():
    sql = "SELECT a FROM t WHERE a = 1\nUNION ALL\nSELECT a FROM u\nUNION ALL\nSELECT a FROM v WHERE a = 3"
    assert steps(sql) == [
        ("Query 1", "Filter", "a = 1", 1),
        ("Query 3", "Filter", "a = 3", 5),
        ("Final", "Union all", "3 queries", 2),
    ]


def test_limit_belongs_to_its_own_query():
    sql = "SELECT * FROM (\n  SELECT * FROM t LIMIT 5\n) x\nLIMIT 2"
    assert steps(sql) == [("x", "Limit", "5 rows", 2), ("Final", "Limit", "2 rows", 4)]
