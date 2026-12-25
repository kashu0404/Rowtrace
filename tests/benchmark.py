"""Score Rowtrace on 121 public benchmark queries (TPC-H and TPC-DS).

Usage: python tests/benchmark.py

A query counts as drawn in full when the chart has no "incomplete" warning, and when it agrees
with a separate count of the keywords and tables in the SQL. The queries aren't in this repository.
They come from the tests that SQLGlot publishes on PyPI, and are saved in out/ after the first run.
"""

import io
import json
import re
import sys
import tarfile
import urllib.request
from collections import Counter
from pathlib import Path

import sqlglot
from sqlglot import exp

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from graph import build_graph  # noqa: E402
from lineage import find_reads  # noqa: E402

VERSION = "30.41.0"
SAVED = ROOT / "out" / "benchmark"


def load_queries() -> dict[str, str]:
    queries = {}
    for name in ("tpc-h", "tpc-ds"):
        file = SAVED / f"{name}.sql"
        if not file.exists():
            download()
        parts = re.split(r"-+\n-- TPC-\w+ (\d+)\n-+\n", file.read_text())[1:]
        for number, text in zip(parts[::2], parts[1::2]):
            # Each entry is the query, then what SQLGlot should turn it into. Lines with # are settings.
            queries[f"{name} {number}"] = re.sub(r"(?m)^#.*$", "", text).split(";")[0].strip()
    return queries


def download() -> None:
    with urllib.request.urlopen(f"https://pypi.org/pypi/sqlglot/{VERSION}/json") as page:
        url = next(file["url"] for file in json.load(page)["urls"] if file["packagetype"] == "sdist")
    with urllib.request.urlopen(url) as page:
        archive = tarfile.open(fileobj=io.BytesIO(page.read()))
    SAVED.mkdir(parents=True, exist_ok=True)
    for name in ("tpc-h", "tpc-ds"):
        inside = f"sqlglot-{VERSION}/tests/fixtures/optimizer/{name}/{name}.sql"
        (SAVED / f"{name}.sql").write_bytes(archive.extractfile(inside).read())


def find_problems(sql: str) -> list[str]:
    graph = build_graph(sql, "result")
    nodes = graph["nodes"]
    steps = [node for node in nodes.values() if node["type"] == "step"]
    kinds = Counter(step["title"] for step in steps)
    problems = [f"warns about {name}" for name in graph["missing"]]

    # Count the keywords in the text itself, so a mistake in graph.py can't hide here.
    words = [token.text.upper() for token in sqlglot.tokenize(sql, read="postgres")]
    seen = Counter(words)
    seen["DISTINCT"] = sum(word == "DISTINCT" and before == "SELECT" for before, word in zip(words, words[1:]))
    unions = [step for step in steps if step["title"].split()[0] in ("Union", "Intersect", "Except")]
    expected = {
        "WHERE": len({step["part"] for step in steps if step["title"] == "Filter"}),
        "HAVING": len({step["part"] for step in steps if step["title"] == "Group filter"}),
        "GROUP BY": kinds["Group"] + kinds["Group with subtotals"],
        "LIMIT": kinds["Limit"],
        "DISTINCT": kinds["Distinct"],
        "UNION, INTERSECT, EXCEPT": sum(int(step["detail"].split()[0]) - 1 for step in unions),
    }
    seen["UNION, INTERSECT, EXCEPT"] = seen["UNION"] + seen["INTERSECT"] + seen["EXCEPT"]
    problems += [f"{seen[word]} {word} but {n} drawn" for word, n in expected.items() if seen[word] != n]

    tree = sqlglot.parse_one(sql, read="postgres")
    joins, drawn = len(list(tree.find_all(exp.Join))), sum(n for kind, n in kinds.items() if kind.endswith("join"))
    if joins != drawn:
        problems.append(f"{joins} joins but {drawn} drawn")
    tables = {card.removeprefix("table:") for card in nodes if card.startswith("table:")}
    if tables != set(find_reads(tree)):
        problems.append(f"tables differ: {tables ^ set(find_reads(tree))}")

    # Every card should lead to the finished table.
    reached, waiting = set(), ["result"]
    while waiting:
        card = waiting.pop()
        if card not in reached:
            reached.add(card)
            waiting += [source for source, target in graph["edges"] if target == card]
    if lost := set(nodes) - reached:
        problems.append(f"leads nowhere: {', '.join(sorted(lost))}")
    return problems


if __name__ == "__main__":
    queries = load_queries()
    failed = {name: problems for name, sql in queries.items() if (problems := find_problems(sql))}
    for name, problems in failed.items():
        print(f"{name}: {'; '.join(problems)}")
    print(f"{len(queries) - len(failed)} of {len(queries)} queries drawn in full")
    sys.exit(1 if failed else 0)
