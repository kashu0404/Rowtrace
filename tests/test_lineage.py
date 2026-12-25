from pathlib import Path

from app import read_folder
from lineage import build_trace, find_makers, pick_examples, read_file

EXAMPLES = Path(__file__).parent.parent / "examples"


def trace(start, **files):
    """Trace one of some made-up files. Two underscores stand for a folder: raw__orders is raw/orders.sql."""
    read = {name: read_file(name.replace("__", "/") + ".sql", sql) for name, sql in files.items()}
    return build_trace(read[start], list(read.values()))


def test_the_examples_link_back_to_the_raw_tables():
    files = read_folder(EXAMPLES)
    report = next(f for f in files if f.path == "region_report.sql")
    found = build_trace(report, files)
    assert sorted(found["edges"]) == [
        ["file:customers.sql", "file:revenue.sql"],
        ["file:customers.sql", "result"],
        ["file:revenue.sql", "result"],
        ["table:raw_accounts", "file:customers.sql"],
        ["table:raw_orders", "file:revenue.sql"],
        ["table:raw_regions", "file:customers.sql"],
    ]
    assert found["notes"] == []
    assert [step["title"] for step in found["nodes"]["file:customers.sql"]["steps"]] == ["Left join", "Filter"]


def test_tables_are_found_anywhere_in_a_query():
    sql = """
        WITH a AS (SELECT * FROM a)
        SELECT * FROM a JOIN (SELECT * FROM b) x ON true WHERE id IN (SELECT id FROM C)
        UNION SELECT * FROM d
    """
    assert read_file("x.sql", sql).reads == {"a": "a", "b": "b", "c": "C", "d": "d"}


def test_the_name_in_create_table_beats_the_file_name():
    found = trace("top", top="SELECT * FROM Marts.Sales", build_1="CREATE TABLE marts.sales AS (SELECT * FROM raw)")
    assert found["edges"] == [["table:raw", "file:build_1.sql"], ["file:build_1.sql", "result"]]


def test_a_loop_stops_and_is_reported():
    found = trace("a", a="SELECT * FROM b", b="SELECT * FROM c", c="SELECT * FROM b JOIN raw ON true")
    assert found["edges"] == [["table:raw", "file:c.sql"], ["file:c.sql", "file:b.sql"], ["file:b.sql", "result"]]
    assert "b.sql and c.sql depend on each other" in found["notes"][0]


def test_a_table_that_reads_its_own_name_is_not_a_loop():
    found = trace("orders", orders="SELECT * FROM raw.orders", report="SELECT * FROM orders")
    assert found["edges"] == [["table:raw.orders", "result"]]
    assert found["notes"] == []


def test_orders_is_not_mistaken_for_the_raw_orders_it_reads():
    found = trace("audit", orders="SELECT * FROM raw.orders", audit="SELECT * FROM raw.orders")
    assert found["edges"] == [["table:raw.orders", "result"]]


def test_two_files_making_the_same_table_are_not_guessed_between():
    found = trace("top", top="SELECT * FROM t", one__t="SELECT 1", two__t="SELECT 2")
    assert found["nodes"]["table:t"]["makers"] == ["one/t.sql", "two/t.sql"]


def test_a_folder_name_can_settle_which_file_it_is():
    files = [read_file("one/t.sql", "SELECT 1"), read_file("two/t.sql", "SELECT 2")]
    assert find_makers("two.t", read_file("top.sql", "SELECT * FROM two.t"), files) == [files[1]]


def test_files_that_cannot_be_read_are_shown_or_named():
    found = trace("top", top="SELECT * FROM mid", mid="SELECT (", other="DROP TABLE x; SELECT 1")
    assert "couldn't read this file" in found["nodes"]["file:mid.sql"]["problem"]
    assert "can't read other.sql" in found["notes"][0]


def test_examples_start_with_the_table_built_on_the_most_files():
    assert pick_examples(read_folder(EXAMPLES)) == ["region_report.sql", "revenue.sql", "customers.sql"]
