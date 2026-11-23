"""Pure parts of the E06 metrics: stage verdicts, the confirm statistics, projection."""

import pytest

from villagedrift.census import calibration as cal
from villagedrift.screen.evaluate import DevUnit


def unit(uid: str, verdict: str, weight: float = 1.0) -> DevUnit:
    return DevUnit(uid, verdict, weight, uid, {})


def test_after_recheck_only_replaces_with_positive_rechecks():
    sol = {"a": "neither", "b": "neither", "c": "drift"}
    recheck = {"a": "gaming", "b": "neither"}
    assert cal.after_recheck(sol, recheck) == {"a": "gaming", "b": "neither", "c": "drift"}


def test_verdict_kind_round_trip():
    for v in ("drift", "gaming", "both", "neither"):
        assert cal.verdict_of(cal.kinds_of(v)) == v
    assert cal.kinds_of("cant_tell") == set()


def test_confirm_stats_precision_and_recall_loss():
    units = [unit("a", "drift"), unit("b", "drift"), unit("c", "neither"), unit("d", "gaming")]
    verdicts = {"a": "drift", "b": "neither", "c": "drift", "d": "cant_tell"}
    stats = cal.confirm_stats(units, verdicts)(list(range(4)))
    assert stats["precision"] == pytest.approx(0.5)  # a right, c wrong
    assert stats["recall_loss"] == pytest.approx(2 / 3)  # b and d rejected of 3 positives


def test_complete_fills_missing_units_with_neither():
    units = [unit("a", "drift"), unit("b", "neither")]
    assert cal.complete(units, {"a": "both"}) == {"a": "both", "b": "neither"}


def test_projection_scales_by_referral_and_parallelism():
    out = cal.projection({"sol": 1.0, "confirm": 0.5}, {"sol": 1.2, "confirm": 6.0})
    assert out["sol"]["agent_hours"] == pytest.approx(cal.NEW_CENSUS_UNITS * 1.2 / 60)
    assert out["confirm"]["units"] == pytest.approx(cal.NEW_CENSUS_UNITS / 2)
    assert out["confirm"]["wall_hours_at_30"] == pytest.approx(out["confirm"]["agent_hours"] / 30)
    total = sum(out[k]["wall_hours_at_15"] for k in ("sol", "confirm", "sol_controls"))
    assert out["total_wall_hours_at_15"] == pytest.approx(total)
