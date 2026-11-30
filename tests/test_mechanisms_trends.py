from datetime import date

import numpy as np
import pytest

from villagedrift.mechanisms import fe, generations, models, over_time
from villagedrift.mechanisms.frame import Frame, lineages, snapshot_date


def frame(rows: list[tuple[str, str, str, str, int, int]]) -> Frame:
    """rows: (agent, model, goal, day, drift, gaming)."""
    a, m, g, d, dr, ga = (np.array(c) for c in zip(*rows, strict=True))
    return Frame(
        unit_id=np.char.add(np.char.add(a, "_"), d),
        agent_id=a,
        model=m,
        goal_key=g,
        day=d.astype("datetime64[D]"),
        flags={"drift": dr.astype(float), "gaming": ga.astype(float)},
        activity=np.ones(len(a)),
    )


def test_demean_and_within_recover_a_group_shifted_slope():
    groups = np.array([0, 0, 0, 1, 1, 1, 2])  # group 2 has one row and is dropped
    x = np.array([0.0, 1, 2, 0, 1, 2, 5])
    y = 2 * x + np.array([10, 10, 10, -3, -3, -3, 0])
    coef, varies = fe.within(y[:, None], x[:, None], groups)
    assert coef[0, 0] == pytest.approx(2)
    assert varies.all()
    assert np.allclose(fe.demean(y[:6, None], groups[:6]).sum(), 0)


def test_within_marks_columns_without_variation():
    groups = np.array([0, 0, 1, 1])
    x = np.array([[1.0, 0], [0, 0], [1, 0], [0, 0]])
    coef, varies = fe.within(np.array([[1.0], [0], [1], [0]]), x, groups)
    assert varies.tolist() == [True, False]
    assert np.isnan(coef[1, 0])


def test_connected_keeps_the_largest_linked_set():
    items = np.array([0, 1, 1, 2, 3, 4])
    groups = np.array([0, 0, 1, 1, 2, 2])  # {0,1,2} linked; {3,4} linked
    assert fe.connected(items, groups).tolist() == [0, 1, 2]


def test_cluster_draws_resample_whole_clusters():
    clusters = np.array([0, 0, 1, 1])
    draws = fe.cluster_draws(clusters, lambda idx: np.array([len(idx)]), reps=50)
    assert set(draws[:, 0].tolist()) == {4}


def test_peer_rates_exclude_the_row_itself():
    y = np.array([[1.0], [0.0], [0.0], [1.0]])
    cells = np.array([0, 0, 0, 1])
    peers, has = models.peer_rates(y, cells)
    assert has.tolist() == [True, True, True, False]
    assert peers[:3, 0].tolist() == [0.0, 0.5, 0.5]
    assert np.isnan(peers[3, 0])


def test_model_difference_on_shared_goal_days():
    rows = [
        ("a", "m1", "g", "2026-01-05", 1, 0),
        ("b", "m2", "g", "2026-01-05", 0, 0),
        ("a", "m1", "g", "2026-01-06", 1, 0),
        ("b", "m2", "g", "2026-01-06", 0, 1),
        ("c", "m3", "h", "2026-01-06", 1, 1),  # alone on its goal
    ]
    fr = frame(rows)
    info = {m: lineages()["gpt-5.5"].__class__(m, m, "Lab", "L") for m in ("m1", "m2", "m3")}
    result = models.analyse(fr, info)
    m1 = result["models"]["m1"]
    assert m1["shared_goal_days"] == 2
    assert m1["drift"]["goal_day"]["difference"] == pytest.approx(1.0)
    assert result["models"]["m3"]["drift"]["goal_day"] is None
    assert result["models"]["m3"]["drift"]["day"]["difference"] == pytest.approx(0.5)


def test_pair_windows_use_same_agent_and_goal_on_both_sides():
    rows = [
        ("a", "m", "g", "2026-02-02", 0, 0),
        ("a", "m", "g", "2026-02-03", 0, 0),
        ("a", "m", "g", "2026-02-10", 1, 0),
        ("b", "m", "h", "2026-02-02", 0, 0),  # goal only before the cut
        ("b", "m", "k", "2026-02-10", 1, 1),  # different goal after
    ]
    d, w = over_time.pair_windows(frame(rows), date(2026, 2, 10))
    assert w.tolist() == [3.0]
    assert d[0].tolist() == [1.0, 0.0]


def test_snapshot_dates_and_release_rule():
    assert snapshot_date("gpt-5-2025-08-07") == date(2025, 8, 7)
    assert snapshot_date("claude-opus-4-20250514") == date(2025, 5, 14)
    assert snapshot_date("grok-4-0709") is None
    fr = frame([("a", "grok-4-0709", "g", "2025-08-18", 0, 0)])
    assert generations.release_dates(fr) == {"grok-4-0709": date(2025, 8, 18)}


def test_recovery_counts_transitions_within_runs(tmp_path):
    import duckdb

    con = duckdb.connect()
    con.execute("CREATE TABLE goal_runs (agent_model VARCHAR, trajectory VARCHAR)")
    con.execute("INSERT INTO goal_runs VALUES ('m', 'DNDDN'), ('m', 'D'), ('tinker://x', 'DN')")
    c = generations.recovery_counts(con)
    assert c == {"m": {"n": 3, "left": 2, "n2": 2, "left2": 0}}


def test_wls_slope():
    x = np.array([0.0, 1, 2])
    assert generations.wls_slope(x, 3 * x + 1, np.ones(3)) == pytest.approx(3)
