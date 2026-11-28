"""The deterministic census database writer."""

from datetime import date

import duckdb

from villagedrift.census import database as db


def test_write_db_is_byte_stable_for_parquet_and_equal_in_content(tmp_path):
    tables = {name: [] for name in db.TABLES}
    tables["findings"] = [{"finding_id": 0, "day": date(2026, 9, 1), "unit_ids": ["u1", "u2"],
                           "evidence": [{"table": "events", "id": "x", "quote": "q" * 12}]}]  # fmt: skip
    tables["runs"] = [{"run_id": "r1", "minutes": 3.5, "outcome": "ok"}]
    first = db.write_db(tables, tmp_path / "a")
    second = db.write_db(tables, tmp_path / "b")
    assert first == second
    assert db.write_db(tables, tmp_path / "a") == first
    for d in ("a", "b"):
        con = duckdb.connect(str(tmp_path / d / "census.duckdb"), read_only=True)
        assert con.execute("SELECT unit_ids FROM findings").fetchall() == [(["u1", "u2"],)]
        assert con.execute("SELECT count(*) FROM controls").fetchone() == (0,)
        con.close()
