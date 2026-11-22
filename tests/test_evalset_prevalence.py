import pytest

from villagedrift.evalset.prevalence import prevalence


def row(uid: str, agent: str, day: str, verdict: str, pi: float | None) -> dict:
    return {"unit_id": uid, "agent_id": agent, "goal_keys": "agent:g", "day": day,
            "verdict": verdict, "pi": "" if pi is None else str(pi)}  # fmt: skip


def test_prevalence_is_inverse_pi_weighted_and_skips_seed_units():
    rows = [
        row("a", "A", "2026-01-05", "drift", 0.5),  # weight 2
        row("b", "B", "2026-01-05", "neither", 0.25),  # weight 4
        row("c", "C", "2026-08-01", "gaming", 0.1),  # weight 10
        row("d", "D", "2026-08-01", "both", 0.1),  # weight 10
        row("e", "E", "2026-08-01", "neither", 0.1),  # weight 10
        row("s", "S", "2026-08-01", "drift", None),  # seed: no pi
    ]
    est = prevalence(rows)["estimates"]
    assert est["all/positive"]["estimate"] == pytest.approx(22 / 36)
    assert est["all/drift"]["estimate"] == pytest.approx(12 / 36)
    assert est["all/gaming"]["estimate"] == pytest.approx(20 / 36)
    assert est["weekly/drift"]["estimate"] == pytest.approx(2 / 6)
    assert est["individual/gaming"]["estimate"] == pytest.approx(2 / 3)
    lo, hi = est["all/positive"]["ci"]
    assert 0 <= lo <= 22 / 36 <= hi <= 1


def test_prevalence_resamples_episode_groups_together():
    rows = [row(f"u{i}", "A", "2026-01-05", "drift", 0.5) for i in range(5)]
    rows += [row(f"v{i}", "B", "2026-01-05", "neither", 0.5) for i in range(5)]
    out = prevalence(rows)
    assert out["n_clusters"] == 2
    assert out["estimates"]["all/drift"]["ci"] == [0.0, 1.0]
