from pathlib import Path

import duckdb
import pytest
from village_fixture import write_village

from villagedrift.db import register_views
from villagedrift.derive import derive

VILLAGE = "fixture-village"


@pytest.fixture(scope="session")
def built_root(tmp_path_factory) -> Path:
    """A repo root whose synthetic village has every derived table built."""
    root = tmp_path_factory.mktemp("root")
    write_village(root / "data" / "derived" / VILLAGE)
    derive(VILLAGE, root)
    return root


@pytest.fixture(scope="session")
def con(built_root) -> duckdb.DuckDBPyConnection:
    c = duckdb.connect()
    register_views(c, built_root / "data" / "derived" / VILLAGE)
    return c


def rows(con: duckdb.DuckDBPyConnection, sql: str, params: list | None = None) -> list[dict]:
    cur = con.execute(sql, params or [])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
