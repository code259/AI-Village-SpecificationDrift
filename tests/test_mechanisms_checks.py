import numpy as np
import pytest

from villagedrift.mechanisms import drift_gaming, goal_features, hidden, onset, variance


def test_fleiss_kappa_perfect_and_chance():
    assert goal_features.fleiss_kappa([["a"] * 3, ["b"] * 3], ("a", "b")) == pytest.approx(1.0)
    k = goal_features.fleiss_kappa([["a", "b", "a"], ["b", "a", "b"]], ("a", "b"))
    assert k < 0


def test_combine_takes_majority_and_marks_splits():
    rows = [
        {
            "g1": {
                "metric_source": "external",
                "interaction": "competitive",
                "concreteness": "concrete",
                "needs_outside_humans": "yes",
            }
        },
        {
            "g1": {
                "metric_source": "external",
                "interaction": "collaborative",
                "concreteness": "concrete",
                "needs_outside_humans": "no",
            }
        },
        {
            "g1": {
                "metric_source": "none",
                "interaction": "independent",
                "concreteness": "open_ended",
                "needs_outside_humans": "no",
            }
        },
    ]
    labels = goal_features.combine(rows)["labels"]["g1"]
    assert labels["metric_source"] == "external"
    assert labels["interaction"] == goal_features.UNRESOLVED
    assert labels["needs_outside_humans"] == "no"


def test_shapley_values_add_up_to_the_full_set():
    v = {
        ("goal",): 0.2,
        ("model",): 0.1,
        ("week",): 0.05,
        ("goal", "model"): 0.25,
        ("goal", "week"): 0.22,
        ("model", "week"): 0.12,
        ("goal", "model", "week"): 0.27,
    }
    sh = variance.shapley({k: np.array([x]) for k, x in v.items()})
    assert sum(s[0] for s in sh.values()) == pytest.approx(0.27)


def test_residualise_removes_group_means():
    y = np.array([[1.0], [3.0], [5.0], [7.0]])
    r = variance.residualise(y, [np.array([0, 0, 1, 1])])
    assert np.allclose(r.ravel(), [-1, 1, -1, 1])


def test_first_flag_order():
    assert drift_gaming.order("NDNG") == "drift_first"
    assert drift_gaming.order("NGD") == "gaming_first"
    assert drift_gaming.order("NBN") == "same_day"
    assert drift_gaming.order("NDD") is None


def test_onset_bins():
    assert [onset.bin_of(k, "village") for k in (0, 6, 7, 20)] == [0, 6, 7, 7]
    assert [onset.bin_of(k, "individual") for k in (0, 4, 5, 200)] == [0, 0, 1, onset.MAX_WEEKS]


def test_hidden_classify():
    raw = {"table": "computer_use_turns", "role": "behaviour"}
    chat_claim = {"table": "chat_messages", "role": "claim"}
    contra = {"table": "computer_use_turns", "role": "contradiction"}
    spec = {"table": "agent_goals", "role": "assigned_spec"}
    assert hidden.classify([raw, spec]) == {"raw_only": True, "claim_contradicted": False}
    assert hidden.classify([chat_claim, contra]) == {"raw_only": False, "claim_contradicted": True}
    assert hidden.classify([spec])["raw_only"] is None
