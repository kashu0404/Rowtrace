import pytest

from effects import explain


def test_filter_drops_rows():
    effect = explain("Filter", "status = 'paid'")
    assert effect.changes == ["drops"]
    assert effect.text == "Keeps only rows where status = 'paid'."


def test_group_merges_rows():
    effect = explain("Group", "c.region, p.order_date")
    assert effect.changes == ["merges"]
    assert effect.text == "Merges rows into one for each c.region, p.order_date."


@pytest.mark.parametrize(
    "kind, changes",
    [
        ("Inner join", ["drops", "adds"]),
        ("Left join", ["adds"]),
        ("Right join", ["drops", "adds"]),
        ("Full join", ["adds"]),
        ("Cross join", ["adds"]),
    ],
)
def test_join_changes(kind, changes):
    assert explain(kind, "b ON a.x = b.x").changes == changes
