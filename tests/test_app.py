import pytest
from fastapi.testclient import TestClient

from app import create_app


@pytest.fixture
def client(tmp_path):
    folder = tmp_path / "project"
    (folder / "marts").mkdir(parents=True)
    (folder / "node_modules").mkdir()
    (folder / "marts" / "big_ids.sql").write_text("SELECT id FROM t WHERE id > 1")
    (folder / "broken.sql").write_text("SELECT id FROM t\nWHERE (id >")
    (folder / "drop.sql").write_text("DROP TABLE t")
    (folder / "node_modules" / "not_mine.sql").write_text("SELECT 1")
    (tmp_path / "secret.sql").write_text("SELECT 1")
    return TestClient(create_app(folder), base_url="http://127.0.0.1")


def test_lists_the_sql_files(client):
    assert client.get("/api/files").json() == {
        "folder": "project",
        "files": ["broken.sql", "drop.sql", "marts/big_ids.sql"],
    }


def test_a_file_comes_back_as_a_graph(client):
    graph = client.get("/api/graph", params={"file": "marts/big_ids.sql"}).json()
    assert graph["title"] == "big_ids"
    assert graph["edges"] == [["table:t", "step:1"], ["step:1", "result"]]


@pytest.mark.parametrize(
    "file, status, words",
    [
        ("broken.sql", 400, "near line 2"),
        ("drop.sql", 400, "one SELECT query"),
        ("../secret.sql", 404, "no ../secret.sql"),
    ],
)
def test_problems_are_explained(client, file, status, words):
    response = client.get("/api/graph", params={"file": file})
    assert response.status_code == status
    assert words in response.json()["detail"]


def test_other_websites_cannot_use_the_server(client):
    assert client.get("/api/files", headers={"host": "evil.example"}).status_code == 400
