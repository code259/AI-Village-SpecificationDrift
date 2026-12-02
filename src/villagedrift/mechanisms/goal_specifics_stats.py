"""T11 goal-level agreement and goal-cluster inference for binary features."""

from __future__ import annotations

from typing import TypedDict

import numpy as np

from villagedrift.mechanisms import fe
from villagedrift.mechanisms.frame import codes
from villagedrift.mechanisms.goal_features import fleiss_kappa
from villagedrift.screen.metrics import BOOTSTRAP_REPS, BOOTSTRAP_SEED

BINARY = ("no", "yes")
N_LABELLERS = 3
MIN_KAPPA = 0.60
MIN_OVERLAP_PER_LEVEL = 2
MIN_OVERLAP_TOTAL = 5
MIN_FINITE_SHARE = 0.80


class Agreement(TypedDict):
    fleiss_kappa: float | None
    unanimous: int
    n_yes: int
    prevalence: float


class LevelSupport(TypedDict):
    n_goals: int
    n_days: int
    raw_rate: float | None
    overlap_goals: int
    overlap_days: int


class Contrast(TypedDict):
    levels: dict[str, LevelSupport]
    overlap_strata: int
    difference_pp: float | None
    ci_pp: list[float] | None
    p: float | None
    holm_p: float | None
    finite_bootstrap_fits: int | None
    status: str


def combine_labels(
    labellers: list[dict[str, dict[str, str]]], names: list[str]
) -> tuple[dict[str, dict[str, str]], dict[str, Agreement]]:
    ids = sorted(labellers[0])
    majority: dict[str, dict[str, str]] = {g: {} for g in ids}
    agreement: dict[str, Agreement] = {}
    for name in names:
        ratings = [[lab[g][name] for lab in labellers] for g in ids]
        for g, votes in zip(ids, ratings, strict=True):
            majority[g][name] = "yes" if votes.count("yes") > N_LABELLERS // 2 else "no"
        n_yes = sum(labels[name] == "yes" for labels in majority.values())
        agreement[name] = {
            "fleiss_kappa": fleiss_kappa(ratings, BINARY)
            if len({v for votes in ratings for v in votes}) > 1
            else None,
            "unanimous": sum(len(set(votes)) == 1 for votes in ratings),
            "n_yes": n_yes,
            "prevalence": n_yes / len(ids),
        }
    return majority, agreement


def overlap_support(
    flagged: np.ndarray, yes: np.ndarray, goals: np.ndarray, strata: np.ndarray
) -> tuple[dict[str, LevelSupport], int]:
    counts = np.bincount(strata)
    n_yes = np.bincount(strata, weights=yes)
    varies = (n_yes > 0) & (n_yes < counts)
    levels: dict[str, LevelSupport] = {}
    for is_yes, label in enumerate(BINARY):
        side = yes == is_yes
        overlap = side & varies[strata]
        levels[label] = {
            "n_goals": int(np.unique(goals[side]).size),
            "n_days": int(side.sum()),
            "raw_rate": float(flagged[side].mean()) if side.any() else None,
            "overlap_goals": int(np.unique(goals[overlap]).size),
            "overlap_days": int(overlap.sum()),
        }
    return levels, int(varies.sum())


def binary_effect(flagged: np.ndarray, yes: np.ndarray, strata: np.ndarray) -> float:
    """Within-stratum least squares for one binary predictor."""
    counts = np.bincount(strata)
    mixed = np.bincount(strata, weights=yes)
    shares = mixed / np.maximum(counts, 1)
    den = np.dot(mixed, 1 - shares)
    if den == 0:
        return float("nan")
    return float(np.dot(yes - shares[strata], flagged) / den)


def contrast(
    flagged: np.ndarray,
    yes: np.ndarray,
    goals: np.ndarray,
    strata: np.ndarray,
    *,
    eligible: bool = True,
    reps: int = BOOTSTRAP_REPS,
) -> Contrast:
    levels, n_strata = overlap_support(flagged, yes, goals, strata)
    out = Contrast(
        levels=levels,
        overlap_strata=n_strata,
        difference_pp=None,
        ci_pp=None,
        p=None,
        holm_p=None,
        finite_bootstrap_fits=None,
        status="agreement_below_threshold",
    )
    if not eligible:
        return out
    overlap = [row["overlap_goals"] for row in levels.values()]
    if min(overlap) < MIN_OVERLAP_PER_LEVEL or sum(overlap) < MIN_OVERLAP_TOTAL:
        return {**out, "status": "insufficient_overlap"}

    def stat(i: np.ndarray) -> np.ndarray:
        return np.array(binary_effect(flagged[i], yes[i], strata[i]))

    point = binary_effect(flagged, yes, strata)
    goal_codes, _ = codes(goals)
    draws = fe.cluster_draws(goal_codes, stat, reps, BOOTSTRAP_SEED)
    finite = draws[np.isfinite(draws)]
    out["finite_bootstrap_fits"] = len(finite)
    if len(finite) < MIN_FINITE_SHARE * reps:
        return {**out, "status": "insufficient_finite_fits"}
    return {
        **out,
        "status": "tested",
        "difference_pp": 100 * point,
        "ci_pp": (100 * fe.ci(finite)).tolist(),
        "p": (1 + int((np.abs(finite - point) >= abs(point)).sum())) / (len(finite) + 1),
    }


def holm(p_values: dict[str, float]) -> dict[str, float]:
    ordered = sorted(p_values, key=p_values.__getitem__)
    adjusted: dict[str, float] = {}
    previous = 0.0
    for i, key in enumerate(ordered):
        previous = min(1.0, max(previous, (len(ordered) - i) * p_values[key]))
        adjusted[key] = previous
    return adjusted
