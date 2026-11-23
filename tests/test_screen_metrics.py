import math

import pytest

from villagedrift.screen.combine import QuestionSet, combine, max_over_parts, signal
from villagedrift.screen.metrics import (
    Unit,
    assign_folds,
    average_precision,
    cluster_bootstrap,
    ece,
    forward_share,
    oof_forward,
    paired_delta,
    precision,
    recall,
    threshold_for_rate,
)

# --- combination -------------------------------------------------------------------------


def test_signal_by_answer_type():
    assert signal({"type": "noul", "noul": 0.8}, ["true"]) == pytest.approx(0.8)
    assert signal({"type": "noul", "noul": 0.8}, ["false"]) == pytest.approx(0.2)
    choice = {"type": "choice", "probabilities": {"a": 0.5, "b": 0.3, "c": 0.2}}
    assert signal(choice, ["b", "c"]) == pytest.approx(0.5)
    score = {"type": "score", "probabilities": {"0": 0.1, "1": 0.2, "2": 0.7}}
    assert signal(score, ["2"]) == pytest.approx(0.7)
    assert math.isnan(signal({"type": "refusal"}, ["true"]))


def test_split_parts_combine_by_max_per_question():
    parts = [{"drift": 0.2, "gaming": 0.9}, {"drift": 0.6, "gaming": 0.1}]
    assert max_over_parts(parts) == {"drift": 0.6, "gaming": 0.9}


def test_combination_rules():
    s = {"a": 0.5, "b": 0.2}
    assert combine(s, "max", ["a", "b"]) == 0.5
    assert combine(s, "mean", ["a", "b"]) == pytest.approx(0.35)
    assert combine(s, "noisy_or", ["a", "b"]) == pytest.approx(0.6)
    assert combine(s, "max", ["b"]) == 0.2
    assert combine({"a": math.nan}, "mean", ["a"]) == 1.0  # refusals are forwarded


def test_shipped_question_sets_load():
    qs = QuestionSet.load("q1")
    assert set(qs.questions) == set(qs.signals)
    assert all(q["type"] in {"noul", "choice", "score"} for q in qs.questions.values())


# --- weighted metrics --------------------------------------------------------------------


def test_threshold_for_rate_is_weighted_and_forwards_ties():
    scores, w = [0.9, 0.8, 0.8, 0.1], [1.0, 1.0, 1.0, 1.0]
    assert threshold_for_rate(scores, w, 0.25) == 0.9
    assert threshold_for_rate(scores, w, 0.5) == 0.8  # ties at 0.8 both forwarded
    assert threshold_for_rate(scores, [1, 1, 1, 7], 0.5) == 0.1


def test_weighted_recall_precision_forward():
    fwd, y, w = [True, True, False, False], [True, False, True, False], [1.0, 1.0, 3.0, 1.0]
    assert recall(fwd, y, w) == pytest.approx(0.25)
    assert precision(fwd, y, w) == pytest.approx(0.5)
    assert forward_share(fwd, w) == pytest.approx(2 / 6)


def test_average_precision():
    assert average_precision([0.9, 0.8, 0.1], [True, True, False], [1, 1, 1]) == pytest.approx(1.0)
    # ranking P N P: AP = 0.5 * 1 + 0.5 * 2/3
    assert average_precision([0.9, 0.5, 0.1], [True, False, True], [1, 1, 1]) == pytest.approx(
        5 / 6
    )
    # weights count like duplicated units
    assert average_precision([0.9, 0.5, 0.1], [True, False, True], [1, 2, 1]) == pytest.approx(
        average_precision([0.9, 0.5, 0.5, 0.1], [True, False, False, True], [1, 1, 1, 1])
    )


def test_ece_perfect_and_off():
    assert ece(
        [0.25, 0.25, 0.25, 0.25], [True, False, False, False], [1, 1, 1, 1]
    ) == pytest.approx(0)
    assert ece([0.95, 0.95], [False, False], [1, 1]) == pytest.approx(0.95)


# --- folds and bootstrap -----------------------------------------------------------------


def units(n_clusters=20, per=3):
    return [
        Unit(f"u{c}-{i}", y=(c + i) % 2 == 0, weight=1.0 + c % 3, cluster=f"c{c}")
        for c in range(n_clusters)
        for i in range(per)
    ]


def test_folds_keep_clusters_whole_and_balanced():
    us = units()
    folds = assign_folds(us, k=5)
    assert set(folds) == {u.cluster for u in us}
    sizes = [sum(folds[u.cluster] == f for u in us) for f in range(5)]
    assert max(sizes) - min(sizes) <= 3
    assert assign_folds(us, k=5) == folds  # deterministic


def test_oof_threshold_comes_from_other_folds():
    us = [
        Unit("a", True, 1, "c0"),
        Unit("b", False, 1, "c1"),
        Unit("c", True, 1, "c2"),
        Unit("d", False, 1, "c3"),
    ]
    folds = {"c0": 0, "c1": 0, "c2": 1, "c3": 1}
    scores = [0.9, 0.1, 0.4, 0.3]
    # fold 0 is thresholded on fold 1's scores (0.4 at 50%), fold 1 on fold 0's (0.9)
    assert oof_forward(us, scores, folds, 0.5) == [True, False, False, False]


def test_cluster_bootstrap_resamples_whole_clusters():
    us = units(n_clusters=4, per=3)
    draws = cluster_bootstrap(us, lambda idx: {"n": len(idx) % 3}, reps=50)
    assert set(draws["n"]) == {0}  # every draw is a multiple of the cluster size


def test_paired_delta_of_identical_screens_is_zero():
    us = units()
    fwd = [u.y or i % 3 == 0 for i, u in enumerate(us)]
    res = paired_delta(us, fwd, fwd)
    assert res["delta"] == 0 and res["p_better"] == 0


def test_paired_delta_detects_a_better_screen():
    us = units()
    worse = [False] * len(us)
    better = [u.y for u in us]
    res = paired_delta(us, worse, better)
    assert res["delta"] == pytest.approx(1.0) and res["p_better"] == 1.0


def test_combine_pipe_is_the_max_of_its_parts():
    s = {"drift": 0.2, "gaming": 0.1, "gaming_session": 0.7}
    assert combine(s, "mean", ["drift", "gaming|gaming_session"]) == pytest.approx(0.45)
