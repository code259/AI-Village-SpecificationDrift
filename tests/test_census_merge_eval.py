"""E08: pair sampling, episode counts per threshold, and threshold scoring."""

from datetime import date

from villagedrift.census import instances as i
from villagedrift.census import merge_eval as m


def sighting(uid: str, day: int, spec: str) -> i.Sighting:
    finding = {"working_spec": spec, "description": "d", "evidence": []}
    return i.Sighting(uid, "agent", date(2026, 9, day), "g", "drift", finding, 0.9)


def row(pid: str, j: float) -> dict:
    return {"pair_id": pid, "jaccard": j, "bin": m.bin_of(j)}


def test_bin_of_uses_threshold_edges():
    assert [m.bin_of(j) for j in (0.0, 0.049, 0.05, 0.19, 0.2, 1.0)] == [
        0.0,
        0.0,
        0.05,
        0.10,
        0.20,
        0.20,
    ]


def test_episode_counts_match_merge_episodes():
    specs = ["a b c d", "a b c e", "x y", "x y z", "q"]
    s = [sighting(f"u{k}", k + 1, spec) for k, spec in enumerate(specs)]
    rows = m.pair_rows(s)
    counts = m.episode_counts(len(s), rows)
    for t in m.THRESHOLDS:
        assert counts[str(t)] == len(i.merge_episodes(s, min_jaccard=t))


def test_sample_is_deterministic_capped_per_bin_and_weighted():
    rows = [row(f"p{k}", 0.01) for k in range(30)] + [row(f"q{k}", 0.5) for k in range(5)]
    first, second = m.sample_pairs(rows, per_bin=10), m.sample_pairs(list(reversed(rows)), 10)
    assert first == second
    low = [r for r in first if r["bin"] == 0.0]
    high = [r for r in first if r["bin"] == 0.20]
    assert len(low) == 10 and all(r["weight"] == 3.0 for r in low)
    assert len(high) == 5 and all(r["weight"] == 1.0 for r in high)


def test_score_picks_the_threshold_that_matches_judgments():
    sample = [{**row(f"p{k}", j), "weight": 1.0}
              for k, j in enumerate([0.02, 0.03, 0.07, 0.08, 0.15, 0.3])]  # fmt: skip
    same_from_005 = {r["pair_id"]: ("same" if r["jaccard"] >= 0.05 else "different")
                     for r in sample}  # fmt: skip
    out = m.score(sample, same_from_005)
    assert out["chosen_threshold"] == 0.05
    assert out["rules"]["0.05"]["accuracy"] == 1.0
    assert out["counts"]["missing"] == 0


def test_score_ties_keep_the_current_threshold_and_skip_unsure():
    sample = [{**row("p1", 0.3), "weight": 1.0}, {**row("p2", 0.01), "weight": 1.0}]
    out = m.score(sample, {"p1": "same", "p2": "unsure"})
    assert out["chosen_threshold"] == m.CURRENT
    assert out["counts"]["unsure"] == 1
