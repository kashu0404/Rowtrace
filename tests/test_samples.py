import pytest

from app import read_folder
from graph import GraphBuilder
from samples import count_rows, find_data


@pytest.fixture
def count(tmp_path):
    """Count the rows for one of some made-up files, by the step's or table's title."""
    (tmp_path / "a.csv").write_text("id,x\n1,10\n2,20\n3,20\n4,\n")
    (tmp_path / "b.csv").write_text("id,y\n1,p\n1,q\n2,r\n9,s\n")

    def run(start, **files):
        for name, sql in files.items():
            (tmp_path / f"{name}.sql").write_text(sql)
        tables = read_folder(tmp_path)
        table = next(t for t in tables if t.id == f"{start}.sql")
        result = count_rows(table, tables, find_data(sorted(tmp_path.iterdir())))
        builder = GraphBuilder(table.sql)
        nodes = builder.build("result")["nodes"]
        return [(nodes[card]["title"], rows) for card, rows in result["cards"].items()], result

    return run


def steps(rows):
    return [(title, count) for title, count in rows if title not in ("a", "b")]


@pytest.mark.parametrize(
    "sql, expected",
    [
        ("SELECT * FROM a JOIN b USING (id)", [("Inner join", 3), ("result", 3)]),
        ("SELECT * FROM a LEFT JOIN b USING (id)", [("Left join", 5), ("result", 5)]),
        ("SELECT * FROM a FULL JOIN b USING (id)", [("Full join", 6), ("result", 6)]),
        ("SELECT * FROM a, b WHERE a.id = b.id", [("Cross join", 16), ("Filter", 3), ("result", 3)]),
        ("SELECT * FROM a JOIN a c ON true", [("Inner join", 16), ("result", 16)]),
        ("SELECT 1 FROM a, a c", [("Cross join", 16), ("result", 16)]),
        ("SELECT * FROM a WHERE id > 1 AND x = 20", [("Filter", 3), ("Filter", 2), ("result", 2)]),
        ("SELECT x, COUNT(*) FROM a GROUP BY 1 HAVING COUNT(*) > 1", [("Group", 3), ("Group filter", 1), ("result", 1)]),
        ("SELECT SUM(x) FROM a", [("Total", 1), ("result", 1)]),
        ("SELECT DISTINCT x FROM a ORDER BY x LIMIT 2", [("Distinct", 3), ("Limit", 2), ("result", 2)]),
        ("SELECT id FROM a UNION SELECT id FROM b", [("Union", 5), ("result", 5)]),
        ("SELECT id FROM a WHERE x > 10 UNION ALL SELECT id FROM b", [("Filter", 2), ("Union all", 6), ("result", 6)]),
        ("SELECT * FROM a WHERE id IN (SELECT id FROM b WHERE y <> 'r')", [("Filter", 3), ("Filter", 1), ("result", 1)]),
        ("WITH c AS (SELECT * FROM a WHERE x = 20) SELECT * FROM c JOIN b USING (id)", [("Filter", 2), ("Inner join", 1), ("result", 1)]),
        (
            "WITH RECURSIVE r AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM r WHERE n < 5) SELECT * FROM r",
            [("r, query 1", 1), ("Repeat", 5), ("result", 5)],
        ),
    ],
)
def test_rows_after_each_step(count, sql, expected):
    rows, _ = count("top", top=sql)
    assert steps(rows) == expected


def test_a_step_that_needs_the_outer_row_is_left_out(count):
    rows, result = count("top", top="SELECT * FROM a WHERE EXISTS (SELECT 1 FROM b WHERE b.id = a.id)")
    assert steps(rows) == [("Filter", 2), ("result", 2)]  # only the outer filter
    assert result["notes"] == []


def test_tables_from_other_files_are_made_first(count):
    rows, result = count("top", mid="CREATE TABLE mid AS SELECT * FROM a WHERE x = 20", top="SELECT * FROM mid JOIN b USING (id)")
    assert rows == [("mid", 2), ("b", 4), ("Inner join", 1), ("result", 1)]
    assert result["trace"] == {"table:a": 4, "file:mid.sql": 2, "table:b": 4, "result": 1}


def test_missing_data_is_explained(count):
    rows, result = count("top", top="SELECT * FROM a JOIN nowhere USING (id)")
    assert rows == [("a", 4)]
    assert result["notes"] == ["There's no sample data for nowhere, so some row counts are missing."]
    _, result = count("top", top="SELECT * FROM nowhere")
    assert "like nowhere.csv" in result["notes"][0]


def test_sql_cannot_read_other_files(count, tmp_path):
    (tmp_path / "secret.txt").write_text("hello")
    rows, result = count("top", top=f"SELECT * FROM read_csv('{tmp_path}/secret.txt')")
    assert rows == []
    assert "Permission" in result["notes"][0]
