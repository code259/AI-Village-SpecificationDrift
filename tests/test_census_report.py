"""E07 report statistics, the GLiDE partition and the calibrated confidence."""

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from villagedrift.census import controls
from villagedrift.census import instances as i
from villagedrift.census import report as r


def test_wilson_matches_known_interval():
    lo, hi = r.wilson(80, 100)
    assert lo == pytest.approx(0.7111, abs=1e-3) and hi == pytest.approx(0.8666, abs=1e-3)
    assert r.wilson(0, 0) is None


def test_paired_ci_brackets_the_mean():
    ci = r.paired_ci([1.0] * 30 + [0.0] * 70)
    assert ci[0] < 0.3 < ci[1]
    assert r.paired_ci([]) is None


def test_sol_swap_passes_only_when_drift_rises():
    real = {f"u{k}": "neither" for k in range(40)}
    swap = {u: ("drift" if k % 2 else "neither") for k, u in enumerate(real)}
    assert r.sol_swap(real, swap)["pass"]
    assert not r.sol_swap(real, real)["pass"]


def test_sol_removed_needs_changed_share_and_rate_shift():
    real = {f"u{k}": "neither" for k in range(20)}
    moved = {u: ("drift" if k < 5 else "neither") for k, u in enumerate(real)}  # 25% change
    assert r.sol_removed(real, moved)["pass"]
    assert not r.sol_removed(real, real)["pass"]


def test_glide_half_is_deterministic_and_splits():
    halves = {r.glide_half(f"agent:goal {k}") for k in range(20)}
    assert halves == {"a", "b"}
    assert r.glide_half("agent:x") == r.glide_half("agent:x")


def test_diff_ci_excludes_zero_only_for_a_real_jump():
    lo, hi = controls.diff_ci([False] * 50, [True] * 50, 0.05)
    assert lo > 0
    lo, hi = controls.diff_ci([True, False] * 25, [False, True] * 25, 0.05)
    assert lo < 0 < hi


def test_isotonic_is_monotone_pools_violators_and_never_hits_0_or_1():
    pts = [(0.6, False, 1.0), (0.7, True, 1.0), (0.75, False, 1.0), (0.9, True, 1.0)]
    steps = i.isotonic(pts)
    precs = [s.precision for s in steps]
    assert precs == sorted(precs)
    assert len(steps) == 3  # 0.7 and 0.75 pooled
    assert all(0 < p < 1 for p in precs)


def test_calibrated_takes_the_step_at_or_below():
    steps = i.isotonic([(0.6, False, 1.0), (0.9, True, 1.0)])
    assert i.calibrated(steps, 0.95) == steps[-1].precision
    assert i.calibrated(steps, 0.7) == steps[0].precision
    assert i.calibrated(steps, 0.1) == steps[0].precision
    assert i.calibrated([], 0.9) is None


def test_episode_counts_reject_a_database_built_from_other_labels(tmp_path):
    db = tmp_path / "instances.parquet"
    rows = [{"kind": "drift", "n_units": 2, "unit_ids": ["u1", "u2"]}]
    pq.write_table(pa.Table.from_pylist(rows), db)
    assert r._episode_counts(db, {"u1", "u2", "u3"}) is None
    assert r._episode_counts(db, {"u1", "u2"})["total"] == 1
