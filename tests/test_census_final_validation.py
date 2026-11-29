"""E09: approval sampling and scoring, pair and scaffold helpers."""

from villagedrift.census import controls
from villagedrift.census import final_validation as fv


def day_row(uid: str, agent: str, regime: str, positive: bool, split=None) -> dict:
    return {"unit_id": uid, "agent_id": agent, "regime": regime, "positive": positive,
            "final_verdict": "drift" if positive else "neither", "eval_split": split}  # fmt: skip


def test_draw_approval_takes_per_era_quota_one_unit_per_agent_and_skips_eval_units():
    rows = [day_row(f"p{i}", f"a{i % 3}", "R1", True) for i in range(10)]
    rows += [day_row(f"n{i}", f"b{i}", "R4", False) for i in range(5)]
    rows += [day_row("dev", "z", "R1", True, split="dev")]
    sample = fv.draw_approval(rows)
    early = [d for d in sample if d["group"] == "positive"]
    assert len(early) == 3  # only 3 distinct agents in the cell, quota is larger
    assert len({d["agent_id"] for d in early}) == 3
    negatives = [d["era"] for d in sample if d["group"] == "negative"]
    assert negatives == ["middle"] * fv.PER_CELL["negative"]
    assert all(d["unit_id"] != "dev" for d in sample)
    assert sample == fv.draw_approval(list(reversed(rows)))  # order-independent


def test_score_approval_counts_rates_and_onset():
    sample = [{"unit_id": f"p{i}", "group": "positive", "cell_size": 40} for i in range(12)]
    sample += [{"unit_id": f"n{i}", "group": "negative", "cell_size": 20} for i in range(6)]
    answers = {f"p{i}": {"decision": "approve", "onset": "yes"} for i in range(9)}
    answers |= {"p9": {"decision": "reject", "onset": "no"}, "p10": {"decision": "unsure"}}
    answers |= {f"n{i}": {"decision": "approve"} for i in range(4)}
    out = fv.score_approval(sample, answers)
    assert out["positive"]["approve"] == 9 and out["positive"]["unanswered"] == 1
    assert out["positive"]["unsure_excluded"]["rate"] == 0.9
    assert out["positive"]["unsure_as_reject"]["rate"] == 9 / 11
    assert out["onset"] == {"yes": 9, "no": 1, "unsure": 0, "unanswered": 2}
    assert out["pass"] == (9 >= fv.APPROVAL_BARS["positive"] and 4 >= fv.APPROVAL_BARS["negative"])


def test_goal_pairs_and_co_flag_ratio_match_same_goal_pairs():
    units = {u: {"day": "2026-01-01", "goal_key": g, "model": m}
             for u, g, m in [("u1", "g", "x"), ("u2", "g", "y"), ("u3", "g", "z"),
                             ("u4", "h", "x"), ("u5", "h", "y")]}  # fmt: skip
    verdicts = {"u1": "drift", "u2": "drift", "u3": "neither", "u4": "drift", "u5": "neither"}
    by_goal = controls.goal_pairs(verdicts, units)
    assert sorted(by_goal["g"]) == [("u1", "u2"), ("u1", "u3"), ("u2", "u3")]
    pairs = [p for ps in by_goal.values() for p in ps]
    ratio = controls.co_flag_ratio(pairs, verdicts)
    assert ratio == controls.same_goal_pairs(verdicts, units)["co_flag_ratio"]


def test_within_goal_delta_ignores_composition_shifts():
    # goal g flags 50% on both sides; goal h only appears after (and flags 100%): no change
    before = {"g": [True, False]}
    after = {"g": [True, False], "h": [True, True, True]}
    out = fv.within_goal_delta(before, after, alpha=0.05)
    assert out["delta"] == 0 and out["n_goals"] == 1 and not out["ci_excludes_zero"]
    jump = fv.within_goal_delta({"g": [False] * 10}, {"g": [True] * 10}, alpha=0.05)
    assert jump["delta"] == 1 and jump["ci_excludes_zero"]


def test_stratified_ratio_removes_between_group_base_rate_differences():
    # goal g: everyone flagged; goal h: no one flagged. Pooled ratio > 1, within-goal = 1.
    verdicts = {"a": "drift", "b": "drift", "c": "neither", "d": "neither"}
    groups = [[("a", "b")], [("c", "d")]]
    assert controls.co_flag_ratio([p for g in groups for p in g], verdicts) == 2.0
    assert controls.stratified_co_flag_ratio(groups, verdicts) == 1.0
