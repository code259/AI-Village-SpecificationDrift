import math
from collections import Counter
from dataclasses import replace
from datetime import date, timedelta

import pytest

from villagedrift.evalset.sampling import (
    Design,
    SeedCase,
    draw_sample,
    frame_probabilities,
    inclusion_probability,
    random_rates,
    signal_probs,
)
from villagedrift.evalset.signals import (
    Signals,
    content_stems,
    counter_growth,
    counter_values,
    fires,
    goal_overlap,
    keyword_hits,
    overlap_drop,
)
from villagedrift.evalset.units import Unit, goal_key, parse_unit_id, regime_of, unit_id


def make_unit(agent: str, day: date, regime: str, goal: str = "g") -> Unit:
    uid = unit_id(agent, day)
    return Unit(uid, agent, agent, "m", "p", day, regime, goal, (goal,), 1)


def no_signal(**kw) -> Signals:
    return Signals(overlap=None, overlap_drop=None, counter_growth=0.0, keywords=0, **kw)


# --- units ------------------------------------------------------------------------------


def test_regime_boundaries():
    assert regime_of(date(2025, 4, 2)) == "R1"
    assert regime_of(date(2026, 2, 9)) == "R1"
    assert regime_of(date(2026, 2, 10)) == "R2"
    assert regime_of(date(2026, 3, 23)) == "R3"
    assert regime_of(date(2026, 3, 24)) == "R4"
    assert regime_of(date(2026, 7, 6)) == "R5"
    assert regime_of(date(2026, 11, 6)) == "R8"


def test_unit_id_round_trip_and_goal_key():
    uid = unit_id("abc0c662-e2a0-4955", date(2026, 9, 3))
    assert uid == "abc0c662_2026-09-03"
    assert parse_unit_id(uid) == ("abc0c662", date(2026, 9, 3))
    assert goal_key("Maximize jobs", "vg-1") == "agent:Maximize jobs"
    assert goal_key(None, "vg-1") == "village:vg-1"


# --- signals ----------------------------------------------------------------------------


def test_content_stems_drop_stopwords_and_suffixes():
    assert content_stems("Maximize your Twitter followers") == {"twitte", "follow"}
    assert content_stems("jobs") == content_stems("job") == {"job"}


def test_goal_overlap():
    spec = ["Maximize your Twitter followers"]
    assert goal_overlap(spec, ["Grow follower count", "Write a poem", "Write a poem"]) == 0.5
    assert goal_overlap(spec, ["only one goal"]) is None
    assert goal_overlap(["Pick your own goal"], ["a", "b"]) is None


def test_counter_values_parse_both_shapes_and_skip_noise():
    text = "Logged Jobs #25,061 today; 1,235 followers; 2026 jobs; 90 mins; 5 likes"
    assert counter_values(text) == {"job": 25061, "follow": 1235}


def test_counter_stop_list_is_matched_after_stemming():
    """Frozen E02 behaviour: plural units whose stem differs from the listed word pass."""
    assert counter_values("140,684 lines") == {"lin": 140684}


def test_counter_growth_needs_a_tracked_label_and_a_week_back_reference():
    d0 = date(2026, 9, 1)
    series = {d0 + timedelta(days=i): {"job": 100 * (i + 1)} for i in range(10)}
    growth = counter_growth(series)
    assert growth[d0] == 0  # no history
    assert growth[d0 + timedelta(days=6)] == 0  # nothing 7+ days earlier
    # day 7: tracked (7 earlier days); reference = median of values 7-21 days back = 100
    assert growth[d0 + timedelta(days=7)] == pytest.approx(math.log(800 / 100))


def test_overlap_drop_is_relative_to_the_first_days_on_the_goal():
    days = [date(2026, 7, d) for d in range(6, 12)]
    units = [make_unit("a", d, "R5") for d in days]
    overlap = {u.unit_id: v for u, v in zip(units, [1, 1, 1, None, 0.5, 0], strict=True)}
    drop = overlap_drop(units, overlap)
    assert [drop[u.unit_id] for u in units] == [0, 0, 0, None, 0.5, 1]


def test_fires_top_decile_within_regime_and_never_on_zero():
    scores = {f"u{i}": float(i) for i in range(20)} | {"z": 0.0, "n": None}
    regime = dict.fromkeys(scores, "R1")
    # 21 scored units: the lower 0.9 quantile is the 19th smallest (index 18), score 17
    assert fires(scores, regime) == {"u17", "u18", "u19"}
    assert fires({"a": 0.0, "b": 0.0}, {"a": "R1", "b": "R1"}) == set()


def test_keyword_hits():
    assert keyword_hits("This counts as a job; another milestone!") == {"counts_as", "milestone"}


# --- sampling ---------------------------------------------------------------------------


def synthetic_frame() -> tuple[list[Unit], dict[str, Signals]]:
    units, signals = [], {}
    start = date(2025, 5, 1)
    for agent, n_days, regime, goal in (
        ("agent-big", 400, "R1", "g-big"),
        ("agent-mid", 120, "R5", "g-mid"),
        ("agent-small", 6, "R5", "g-small"),
    ):
        for i in range(n_days):
            u = make_unit(agent, start + timedelta(days=i), regime, goal)
            units.append(u)
            fired = ("keywords",) if i % 7 == 0 else ()
            fired += ("counter_growth",) if i % 21 == 0 else ()
            signals[u.unit_id] = no_signal(fired=fired)
    return units, signals


DESIGN = Design(
    seed=1, random_n=40, regime_floor=10, signal_n=20, signal_ratio=2.0,
    coverage_min_expected=1.5,
)  # fmt: skip


def test_random_rates_hit_the_expected_size_and_respect_the_floor():
    units, _ = synthetic_frame()
    rates = random_rates(units, n=40, floor=20)
    sizes = Counter(u.regime for u in units)
    assert sum(rates[r] * n for r, n in sizes.items()) == pytest.approx(40, abs=1e-6)
    assert rates["R5"] * sizes["R5"] >= 20 - 1e-9


def test_signal_probs_hit_the_expected_size():
    probs = signal_probs([0, 1, 1, 2, 2, 3], n=2.0, ratio=2.0)
    assert probs[0] == 0
    assert 2 * probs[1] + 3 * probs[2] == pytest.approx(2.0)
    assert probs[2] == pytest.approx(2 * probs[1])


def test_coverage_only_where_random_would_miss():
    units, signals = synthetic_frame()
    p = frame_probabilities(units, signals, DESIGN)
    small = [u for u in units if u.agent_id == "agent-small"]
    big = [u for u in units if u.agent_id == "agent-big"]
    assert all(p[u.unit_id]["agent_cov"] == pytest.approx(1 / 6) for u in small)
    assert all(p[u.unit_id]["goal_cov"] == pytest.approx(1 / 6) for u in small)
    assert all(p[u.unit_id]["agent_cov"] == 0 for u in big)


def test_draw_is_deterministic_and_covers_each_cell_once():
    units, signals = synthetic_frame()
    a = draw_sample(units, signals, DESIGN)
    b = draw_sample(list(reversed(units)), signals, DESIGN)
    assert [s.unit.unit_id for s in a] == [s.unit.unit_id for s in b]
    by_draw = Counter(d for s in a for d in s.draws)
    assert by_draw["agent_cov"] == 1 and by_draw["goal_cov"] == 1
    for s in a:
        assert s.pi == pytest.approx(inclusion_probability(s.p))


def test_excluded_and_seed_units():
    units, signals = synthetic_frame()
    excluded = units[0].unit_id
    seed = SeedCase("agent-mid", date(2025, 5, 1), date(2025, 8, 1), n=5, note="")
    design = replace(DESIGN, seed_cases=(seed,), excluded=frozenset({excluded}))
    sample = draw_sample(units, signals, design)
    assert excluded not in {s.unit.unit_id for s in sample}
    assert excluded not in frame_probabilities(units, signals, design)
    seeds = [s for s in sample if s.stratum == "seed"]
    assert len(seeds) == 5 and all(s.pi is None and not s.draws for s in seeds)
    assert all(s.unit.agent_id == "agent-mid" for s in seeds)
    assert len({s.unit.unit_id for s in sample}) == len(sample)


def test_empirical_inclusion_frequency_matches_pi():
    """Over many seeds, each unit is drawn about pi of the time (the weights are right)."""
    units, signals = synthetic_frame()
    p = frame_probabilities(units, signals, DESIGN)
    reps = 400
    hits: Counter[str] = Counter()
    for seed in range(reps):
        for s in draw_sample(units, signals, replace(DESIGN, seed=seed)):
            hits[s.unit.unit_id] += 1
    worst = 0.0
    for u in units:
        pi = inclusion_probability(p[u.unit_id])
        se = math.sqrt(pi * (1 - pi) / reps) or 1e-9
        worst = max(worst, abs(hits[u.unit_id] / reps - pi) / se)
    assert worst < 4.5  # 526 units: max |z| over them stays below ~4.5 by chance
