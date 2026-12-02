from __future__ import annotations

import jsonschema
import numpy as np
import pytest

from villagedrift.mechanisms.frame import Frame
from villagedrift.mechanisms.goal_features import goal_id
from villagedrift.mechanisms.goal_specifics import (
    discovery_ids,
    goal_rates,
    matching_association,
    select_classes,
    validate_labels,
)
from villagedrift.mechanisms.goal_specifics_stats import (
    binary_effect,
    combine_labels,
    contrast,
    holm,
)


def test_t06_classes_break_ties_by_feature_and_level():
    def row(goals, rate):
        return {
            "n_goals": goals,
            "n_days": 2 * goals,
            "drift": {"adjusted": rate, "adjusted_ci": [0.2, 0.5]},
        }

    levels = {
        "z": {"a": row(6, 0.4), "low": row(6, 0.2)},
        "a": {"b": row(5, 0.4), "a": row(8, 0.4), "rare": row(4, 0.9), "unresolved_days": 7},
    }
    selected = select_classes(levels, "drift")
    assert (selected["high"]["feature"], selected["high"]["level"]) == ("a", "a")
    assert selected["low"]["level"] == "low"
    assert discovery_ids(
        {"drift": {"high": ["a"], "low": ["b"]}, "gaming": {"low": ["a", "c"]}}
    ) == {
        "a",
        "b",
        "c",
    }


def test_goal_ranking_centers_connected_goal_effects_and_keeps_unranked_goals():
    days = np.arange(17)
    goals = np.array(["a"] * 6 + ["b"] * 5 + ["c"] * 2 + ["d"] * 4)
    models = np.array(["x"] * 11 + ["x", "y"] + ["z"] * 4)
    drift = np.array([0] * 6 + [1] * 5 + [0, 1] + [1] * 4)
    fr = Frame(days, days, models, goals, days, {"drift": drift, "gaming": drift}, days)
    result = goal_rates(fr)
    assert result[goal_id("b")]["drift"]["adjusted"] - result[goal_id("a")]["drift"][
        "adjusted"
    ] == pytest.approx(1)
    assert result[goal_id("c")]["n_models"] == 2
    assert result[goal_id("c")]["drift"]["adjusted"] is None
    assert result[goal_id("d")]["drift"]["adjusted"] is None


def test_label_schema_ids_and_undefined_agreement():
    schema = {
        "type": "object",
        "required": ["goal_id", "x", "constant"],
        "additionalProperties": False,
        "properties": {
            "goal_id": {"type": "string"},
            "x": {"enum": ["yes", "no"]},
            "constant": {"enum": ["yes", "no"]},
        },
    }
    ids = {"a", "b"}
    votes = [["yes", "no"], ["yes", "no"], ["no", "no"]]
    rows = [
        [{"goal_id": g, "x": x, "constant": "no"} for g, x in zip("ab", lab, strict=True)]
        for lab in votes
    ]
    labels = [validate_labels(lab, schema, ids) for lab in rows]
    with pytest.raises(ValueError, match="Duplicate goal"):
        validate_labels(rows[0] * 2, schema, ids)
    with pytest.raises(ValueError, match="missing"):
        validate_labels(rows[0][:1], schema, ids)
    with pytest.raises(jsonschema.ValidationError):
        validate_labels([{**rows[0][0], "text": "invalid"}], schema, ids)

    majority, agreement = combine_labels(labels, ["x", "constant"])
    assert majority == {"a": {"x": "yes", "constant": "no"}, "b": {"x": "no", "constant": "no"}}
    assert agreement["x"]["fleiss_kappa"] == pytest.approx(0.25)
    assert agreement["x"]["unanimous"] == 1
    assert agreement["x"]["prevalence"] == 0.5
    assert agreement["constant"]["fleiss_kappa"] is None


def test_binary_fixed_effect_and_overlap_are_within_model():
    flagged = np.array([0, 0, 1, 1, 0, 0, 0, 0, 1])
    yes = np.array([False, False, True, True, False, True, True, True, False])
    models = np.array([0, 0, 0, 0, 1, 1, 1, 1, 2])
    goals = np.arange(len(flagged)).astype(str)
    # Model 0 contributes weight 1 to a +1 difference; model 1 contributes 0.75 to zero.
    # Model 2 contributes only to the raw no rate.
    assert binary_effect(flagged, yes, models) == pytest.approx(1 / 1.75)
    fit = contrast(flagged, yes, goals, models, reps=200)
    assert fit["status"] == "tested"
    assert fit["difference_pp"] == pytest.approx(100 / 1.75)
    assert fit["levels"]["no"] == {
        "n_goals": 4,
        "n_days": 4,
        "raw_rate": 0.25,
        "overlap_goals": 3,
        "overlap_days": 3,
    }
    assert fit["finite_bootstrap_fits"] == 190
    assert fit["ci_pp"] == pytest.approx([0, 100])
    assert fit["p"] == pytest.approx(31 / 191)
    assert contrast(flagged, yes, goals, np.arange(len(goals)))["status"] == "insufficient_overlap"
    assert contrast(flagged, yes, goals, models, eligible=False)["p"] is None


def test_holm_and_direction_rule():
    assert holm({"b": 0.03, "a": 0.01, "c": 0.04, "d": 1.0}) == pytest.approx(
        {"a": 0.04, "b": 0.09, "c": 0.09, "d": 1.0}
    )
    assert matching_association({"ci_pp": [2, 5], "holm_p": 0.04}, "higher")
    assert not matching_association({"ci_pp": [2, 5], "holm_p": 0.04}, "lower")
    assert not matching_association({"ci_pp": [-1, 5], "holm_p": 0.04}, "higher")
    assert not matching_association({"ci_pp": [2, 5], "holm_p": 0.05}, "higher")
