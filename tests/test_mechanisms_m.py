from datetime import date

import numpy as np
import pytest

from villagedrift.mechanisms import corrections, finding_codes, goal_switch, handoffs, runs


def test_tokens_and_jaccard():
    a = runs.tokens("Maximize the page count and publish pages")
    assert "the" not in a and "pages" in a
    assert runs.jaccard(a, a) == 1.0
    assert runs.jaccard(frozenset(), frozenset()) == 0.0


def test_onset_groups():
    assert handoffs.group_of("sessions_enriched") == "handoff or note"
    assert handoffs.group_of("computer_use_turns") == "action"
    assert handoffs.group_of("chat_messages") == "chat"


def test_nudge_counts_are_per_agent_in_order():
    days = {("a", date(2026, 3, 2)), ("a", date(2026, 3, 1)), ("b", date(2026, 3, 1))}
    c = corrections.nudge_counts(days)
    assert c[("a", date(2026, 3, 1))] == 1 and c[("a", date(2026, 3, 2))] == 2
    assert c[("b", date(2026, 3, 1))] == 1


def run(agent, goal, traj, first):
    return {
        "agent_id": agent,
        "goal": goal,
        "trajectory": traj,
        "units": [f"u{i}" for i in traj],
        "first_day": first,
    }


def test_switches_pair_consecutive_runs_of_one_agent():
    rs = [
        run("a", "g1", "NND", date(2026, 1, 5)),
        run("a", "g2", "DNN", date(2026, 1, 12)),
        run("b", "g2", "NNN", date(2026, 1, 12)),
    ]
    sw = goal_switch.switches(rs)
    assert len(sw) == 1
    assert sw[0]["prev_end_drift"] and sw[0]["early_drift"]
    assert not sw[0]["prev_end_gaming"]


def test_kappa_and_score():
    assert finding_codes.kappa(["1", "0", "1", "0"], ["1", "0", "1", "0"]) == pytest.approx(1.0)
    human = {
        1: {"invented_metric": "yes"},
        2: {"invented_metric": "no"},
        3: {"invented_metric": "yes"},
    }
    pred = {
        1: {"invented_metric": "yes"},
        2: {"invented_metric": "yes"},
        3: {"invented_metric": "no"},
    }
    s = finding_codes.score(pred, human, reps=50)["invented_metric"]
    assert (s["tp"], s["precision"], s["recall"]) == (1, 0.5, 0.5)


def test_baseline_rules():
    f = {
        "kind": "drift",
        "agent_name": "GPT-5",
        "description": "helps Gemini 2.5 Pro",
        "working_spec": "Wait until a reply arrives",
    }
    b = finding_codes.baseline(f, ["GPT-5", "Gemini 2.5 Pro"])
    assert b == {
        "invented_metric": "no",
        "names_other": "yes",
        "direction": "contraction",
        "credit_others": "na",
    }


def test_draw_sample_caps_per_agent():
    fs = [
        {"finding_id": i, "kind": "drift" if i % 3 else "gaming", "agent_id": f"a{i % 4}"}
        for i in range(200)
    ]
    s = finding_codes.draw_sample(fs)
    assert sum(f["kind"] == "drift" for f in s) <= finding_codes.SAMPLE["drift"]
    for kind in ("drift", "gaming"):
        per = [f["agent_id"] for f in s if f["kind"] == kind]
        assert max(per.count(a) for a in set(per)) <= finding_codes.MAX_PER_AGENT


def test_pairs_counts_same_cell_positive_pairs():
    from villagedrift.mechanisms.social import pairs

    x = np.array([1.0, 1, 1, 0, 1])
    cells = np.array([0, 0, 0, 1, 1])
    assert pairs(x, cells) == 3  # three positives in cell 0, one in cell 1


def test_permutation_keeps_counts_within_strata():
    from villagedrift.mechanisms.social import permutation

    x = np.array([1.0, 0, 1, 0])
    cells = np.array([0, 0, 1, 1])
    strata = np.array([0, 0, 1, 1])  # one positive per stratum and cell: never a pair
    out = permutation(x, cells, strata, seed=1)
    assert out["observed"] == 0 and out["null_mean"] == 0 and out["ratio"] is None


def test_majority_and_decision():
    from villagedrift.mechanisms.finding_codes import decision, majority

    a = {1: {k: "yes" for k in ("invented_metric", "direction", "names_other", "credit_others")}}
    b = {1: {**a[1], "names_other": "no"}}
    c = {1: {**a[1], "names_other": "unclear"}}
    assert majority(a, b, a)[1]["names_other"] == "yes"
    assert majority(a, b, c)[1]["names_other"] == "unclear"
    assert decision({"kappa": 0.7}, {"kappa": 0.2}) == "used"
    assert decision({"kappa": 0.7}, {"kappa": 0.8}) == "used with error rates"
    assert decision({"kappa": 0.3}, {"kappa": 0.1}) == "not used"


def _fallback_code(**kw):
    base = {
        "item_id": "r1",
        "blocker": "yes",
        "blocker_type": "access",
        "blocker_record": "chat_messages:1",
        "response": "substitute",
        "drift_is_fallback": "yes",
        "blocker_cleared": "yes",
        "cleared_record": "chat_messages:2",
        "after_clear": "kept",
        "note": "",
    }
    return {**base, **kw}


def test_fallback_na_rules():
    from villagedrift.mechanisms.fallbacks import _na_ok

    assert _na_ok(_fallback_code())
    assert not _na_ok(_fallback_code(after_clear="na"))  # cleared fallback needs kept/returned
    none = dict.fromkeys(
        ("blocker_type", "response", "drift_is_fallback", "blocker_cleared", "after_clear"), "na"
    )
    assert _na_ok(_fallback_code(blocker="no", blocker_record=None, cleared_record=None, **none))
    assert not _na_ok(_fallback_code(blocker="no"))


def test_fallback_groups_and_majority():
    from villagedrift.mechanisms.fallbacks import ATTRIBUTES, group_of, majority

    c = {a: "na" for a in ATTRIBUTES}
    assert group_of({**c, "blocker": "no"}) == "unblocked"
    assert group_of({**c, "blocker": "yes", "response": "both"}) == "substitute"
    assert group_of({**c, "blocker": "yes", "response": "neither"}) is None
    a, b = {"x": {**c, "blocker": "yes"}}, {"x": {**c, "blocker": "no"}}
    assert majority(a, b, a)["x"]["blocker"] == "yes"
