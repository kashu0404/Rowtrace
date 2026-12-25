from pathlib import Path

from app import read_folder
from lineage import build_table, build_trace, find_makers, pick_examples, read_file

EXAMPLES = Path(__file__).parent.parent / "examples"


def trace(start, **files):
    """Trace one of some made-up files. Two underscores stand for a folder: raw__orders is raw/orders.sql."""
    read = [table for name, sql in files.items() for table in read_file(name.replace("__", "/") + ".sql", sql)]
    return build_trace(next(t for t in read if t.id == f"{start}.sql"), read)


def test_the_examples_link_back_to_the_raw_tables():
    files = read_folder(EXAMPLES)
    report = next(f for f in files if f.id == "region_report.sql")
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
    assert read_file("x.sql", sql)[0].reads == {"a": "a", "b": "b", "c": "C", "d": "d"}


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
    files = [*read_file("one/t.sql", "SELECT 1"), *read_file("two/t.sql", "SELECT 2")]
    assert find_makers("two.t", read_file("top.sql", "SELECT * FROM two.t")[0], files) == [files[1]]


def test_files_that_cannot_be_read_are_shown_or_named():
    found = trace("top", top="SELECT * FROM mid", mid="SELECT (", other="DROP TABLE x")
    assert "couldn't read this file" in found["nodes"]["file:mid.sql"]["problem"]
    assert "can't read all of other.sql" in found["notes"][0]


def test_examples_start_with_the_table_built_on_the_most_files():
    assert pick_examples(read_folder(EXAMPLES)) == ["region_report.sql", "revenue.sql", "customers.sql"]


SCRIPT = """DROP TABLE IF EXISTS sales;

CREATE TEMP TABLE tmp AS
SELECT * FROM raw_sales WHERE ok;

CREATE TABLE sales AS SELECT * FROM tmp;
DELETE FROM sales WHERE day = 1;
SELECT ( FROM broken;
"""


def test_a_script_can_make_several_tables():
    tables = read_file("etl.sql", SCRIPT)
    assert [(t.id, t.first_line) for t in tables] == [("etl.sql:tmp", 3), ("etl.sql:sales", 6), ("etl.sql:etl", 8)]
    assert "near line 8" in tables[2].problem

    page = build_table(tables[1], tables)
    assert page["trace"]["edges"] == [["table:raw_sales", "file:etl.sql:tmp"], ["file:etl.sql:tmp", "result"]]
    assert page["missing"] == ["DELETE on this table, in another statement"]


def test_a_temporary_table_is_only_seen_in_its_own_file():
    tables = [*read_file("etl.sql", SCRIPT), *read_file("top.sql", "SELECT * FROM tmp")]
    assert find_makers("tmp", tables[-1], tables) == []
    assert find_makers("tmp", tables[1], tables) == [tables[0]]


def test_with_in_front_of_insert_is_not_a_table():
    [table] = read_file("x.sql", "WITH a AS (SELECT * FROM b) INSERT INTO c SELECT * FROM a")
    assert (table.makes, table.reads) == ("c", {"b": "b"})
