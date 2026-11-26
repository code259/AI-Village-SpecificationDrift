"""Episode merging and the deterministic instance database writer."""

from datetime import date

import duckdb

from villagedrift.census import instances as i


def sighting(uid: str, day: int, spec: str, kind: str = "drift", goal: str = "g") -> i.Sighting:
    finding = {"working_spec": spec, "description": "d", "evidence": []}
    return i.Sighting(uid, "agent", date(2026, 9, day), goal, kind, finding, 0.9)


def test_merge_joins_close_similar_sightings_only():
    s = [
        sighting("u1", 1, "counting self-made records as completed jobs"),
        sighting("u2", 3, "counts self-made records as completed jobs"),
        sighting("u3", 10, "counts self-made records as completed jobs"),  # gap > 3 days
        sighting("u4", 11, "writing poetry for the village blog"),  # different divergence
        sighting("u5", 11, "counts self-made records as jobs", kind="gaming"),  # other kind
        sighting("u6", 2, "counting self-made records as completed jobs", goal="h"),
    ]
    episodes = [[x.unit_id for x in ep] for ep in i.merge_episodes(s)]
    assert sorted(episodes) == [["u1", "u2"], ["u3"], ["u4"], ["u5"], ["u6"]]


def test_jaccard_ignores_stopwords_and_case():
    assert i.jaccard("The Jobs done", "jobs DONE") == 1.0
    assert i.jaccard("", "") == 0.0


def test_write_db_is_byte_stable_for_parquet_and_equal_in_content(tmp_path):
    tables = {name: [] for name in i.TABLES}
    tables["instances"] = [{"episode_id": "e1", "first_day": date(2026, 9, 1), "n_units": 2,
                            "unit_ids": ["u1", "u2"],
                            "evidence": [{"table": "events", "id": "x", "quote": "q" * 12}]}]  # fmt: skip
    tables["runs"] = [{"run_id": "r1", "minutes": 3.5, "outcome": "ok"}]
    first = i.write_db(tables, tmp_path / "a")
    second = i.write_db(tables, tmp_path / "b")
    assert first == second
    rebuilt = i.write_db(tables, tmp_path / "a")
    assert rebuilt == first
    for d in ("a", "b"):
        con = duckdb.connect(str(tmp_path / d / "instances.duckdb"), read_only=True)
        assert con.execute("SELECT n_units, unit_ids FROM instances").fetchall() == [
            (2, ["u1", "u2"])
        ]
        assert con.execute("SELECT count(*) FROM controls").fetchone() == (0,)
        con.close()


def test_gap_pairs_are_the_pairs_the_text_test_decides():
    s = [
        sighting("u1", 1, "alpha beta"),
        sighting("u2", 3, "gamma delta"),
        sighting("u3", 10, "gamma delta"),  # gap > 3 days
        sighting("u4", 4, "alpha", kind="gaming"),
    ]
    assert [(a.unit_id, b.unit_id) for a, b in i.gap_pairs(s)] == [("u1", "u2")]
    assert len(i.merge_episodes(s)) == 4
    assert len(i.merge_episodes(s, min_jaccard=0.0)) == 3
