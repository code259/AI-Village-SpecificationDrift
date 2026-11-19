import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import create_app  # noqa: E402
from fixture import write_fixture  # noqa: E402


@pytest.fixture
def client(tmp_path):
    write_fixture(tmp_path)
    return TestClient(create_app(tmp_path))


def test_meta(client):
    m = client.get("/api/meta").json()
    assert len(m["agents"]) == 2 and "computer_use_turns" in m["tables"]


@pytest.mark.parametrize("unit", ["session", "agent-day", "memory"])
def test_sample_reproducible(client, unit):
    a = client.get(f"/api/sample?unit={unit}&seed=7&n=3").json()
    b = client.get(f"/api/sample?unit={unit}&seed=7&n=3").json()
    assert a == b and len(a["items"]) == min(3, a["population"]) > 0


def test_sample_filters(client):
    r = client.get("/api/sample?unit=session&agent=a1&n=10").json()
    assert r["population"] == 3 and {i["agent_id"] for i in r["items"]} == {"a1"}


def test_session(client):
    s = client.get("/api/session/s0").json()
    assert [t["id"] for t in s["turns"]] == ["t00", "t01"]
    assert len(s["turns"][0]["output"]) == 20_000 and s["turns"][0]["output_len"] == 30_000
    assert s["goals"]["village"][0]["id"] == "vg1" and s["goals"]["agent"][0]["id"] == "ag1"
    assert [e["id"] for e in s["closing"]] == ["e0"]
    assert s["next_memory"]["id"] == "m0"
    assert "agent_messages_json" not in s["turns"][0]


def test_agent_day(client):
    d = client.get("/api/agent-day/a1/2026-03-02").json()
    assert {i["kind"] for i in d["items"]} == {"chat", "event", "session", "memory"}
    assert d["prev"] is None and d["next"] is None


def test_memory(client):
    assert len(client.get("/api/memory/a1").json()) == 3
    m = client.get("/api/memory-snapshot/m2").json()
    assert m["prev_id"] == "m0"
    assert {"op": "add", "lines": ["- item 2"]} in m["diff"]


def test_raw(client):
    r = client.get("/api/raw/computer_use_turns/t00?session_id=s0").json()
    assert r["agent_messages_json"] == "{}"
    assert client.get("/api/raw/nope/x").status_code == 409


def test_missing_turns(tmp_path):
    write_fixture(tmp_path, with_turns=False)
    c = TestClient(create_app(tmp_path))
    assert c.get("/api/session/s0").json()["turns"] is None
    assert c.get("/api/raw/computer_use_turns/t00").json() == {"missing": "computer_use_turns"}
