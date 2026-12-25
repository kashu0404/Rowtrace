from pathlib import Path

from rowtrace import Step, find_steps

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


def test_a_comment_after_the_last_semicolon_is_fine():
    assert len(find_steps("SELECT * FROM t WHERE a = 1;\n-- done")) == 1
