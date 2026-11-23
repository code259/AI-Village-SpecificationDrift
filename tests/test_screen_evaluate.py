import pytest

from villagedrift.screen import evaluate as ev


def dev_units(n=40):
    verdicts = ["drift", "neither", "gaming", "neither", "both"]
    units = []
    for i in range(n):
        sig = {
            "overlap_drop": i % 7,
            "counter_growth": i % 5,
            "keywords": i % 3,
            "signal_score": i % 2,
        }
        units.append(ev.DevUnit(f"u{i:02d}", verdicts[i % 5], 1.0 + i % 3, f"c{i // 2}", sig))
    units.append(ev.DevUnit("seed-pos", "both", None, "cs", dict.fromkeys(sig, 0)))
    units.append(ev.DevUnit("seed-neg", "neither", None, "cs", dict.fromkeys(sig, 0)))
    return units


def test_cheap_signal_score_ranks_whole_signals_first():
    dev = dev_units()
    s = ev.cheap_signal_scores(dev)
    by_score = {u.unit_id: u.signals["signal_score"] for u in dev}
    ones = [s[u] for u in s if by_score[u] == 1]
    zeros = [s[u] for u in s if by_score[u] == 0]
    assert min(ones) > max(zeros)


def test_report_keeps_seeds_out_of_weighted_metrics():
    dev = dev_units()
    perfect = {u.unit_id: float(u.is_("positive")) for u in dev}
    rep = ev.report(dev, perfect)
    assert rep["in_sample"]["recall"]["estimate"] == pytest.approx(1.0)
    assert rep["seed_forwarded"] == {"positive": 1, "n_positive": 1, "neither": 0, "n_neither": 1}


def test_compare_prefers_the_better_ranking():
    dev = dev_units()
    # verdicts cycle with period 5, so 3 in 5 units are positive: rank one positive kind low
    good = {u.unit_id: float(u.is_("positive")) + i / 1000 for i, u in enumerate(dev)}
    bad = {u.unit_id: float(u.verdict in {"neither", "both"}) + i / 1000 for i, u in enumerate(dev)}
    assert ev.compare(dev, bad, good)["delta"] > 0


def test_uncertain_band_lifts_only_band_units():
    from villagedrift.screen.run import ScreenConfig
    from villagedrift.screen.state import StateConfig

    dev = [ev.DevUnit(f"u{i}", "neither", 1.0, f"c{i}", {}) for i in range(10)]
    rows = {u.unit_id: {"signals": {"a": i / 10, "b": 0.95}} for i, u in enumerate(dev)}
    cfg = ScreenConfig("x", "glide", StateConfig(1), "q1", "mean", ("a",), ("b",), (0.3, 0.6))
    s = ev.config_scores(cfg, rows, dev)
    # forwarding 30% stops at 0.7 and 60% at 0.4: units scoring 0.4, 0.5, 0.6 get the max
    assert [s[f"u{i}"] for i in range(10)] == [0.0, 0.1, 0.2, 0.3, 0.95, 0.95, 0.95, 0.7, 0.8, 0.9]


def test_oof_detail_reports_each_kind_and_the_watch_set():
    dev = dev_units()
    good = {u.unit_id: float(u.is_("positive")) + i / 1000 for i, u in enumerate(dev)}
    rep = ev.report(dev, good, watch={"u00", "u01"})
    assert set(rep["oof_by_rate"]["0.8"]) >= {"positive", "drift", "gaming", "precision"}
    assert rep["watch_forwarded"]["n"] == 2
