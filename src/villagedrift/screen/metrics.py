"""Weighted screen metrics on dev, cluster-bootstrap CIs and grouped cross-validation.

Every metric is weighted by the E02 inclusion weights (1 / pi), so it estimates the
population of agent-days. Seed units have no pi and are scored separately. Clusters are the
E02 split groups (connected components of agent x goal), so all units of one episode
resample, and fall in a fold, together.

The screen forwards a unit when its score is at or above a threshold. The threshold for a
forwarding rate r is the score at which the weighted share of units forwarded first reaches
r (ties at the threshold are all forwarded).
"""

from __future__ import annotations

import hashlib
import math
import random
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass

BOOTSTRAP_REPS = 2000
BOOTSTRAP_SEED = 23
CI = (0.025, 0.975)
ECE_BINS = 10
N_FOLDS = 5
FOLD_SEED = 20261122


@dataclass(frozen=True)
class Unit:
    unit_id: str
    y: bool  # the target (positive, drift or gaming)
    weight: float
    cluster: str


def threshold_for_rate(scores: Sequence[float], weights: Sequence[float], rate: float) -> float:
    """Highest threshold whose weighted forwarding share reaches `rate`."""
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    total = sum(weights)
    cum = 0.0
    for i in order:
        cum += weights[i]
        if cum >= rate * total - 1e-12:
            return scores[i]
    return scores[order[-1]]


def _wsum(weights: Sequence[float], mask: Sequence[bool]) -> float:
    return sum(w for w, m in zip(weights, mask, strict=True) if m)


def recall(fwd: Sequence[bool], y: Sequence[bool], w: Sequence[float]) -> float:
    pos = _wsum(w, y)
    hit = _wsum(w, [f and t for f, t in zip(fwd, y, strict=True)])
    return hit / pos if pos else math.nan


def precision(fwd: Sequence[bool], y: Sequence[bool], w: Sequence[float]) -> float:
    sent = _wsum(w, fwd)
    hit = _wsum(w, [f and t for f, t in zip(fwd, y, strict=True)])
    return hit / sent if sent else math.nan


def forward_share(fwd: Sequence[bool], w: Sequence[float]) -> float:
    return _wsum(w, fwd) / sum(w)


def average_precision(scores: Sequence[float], y: Sequence[bool], w: Sequence[float]) -> float:
    """Weighted area under the precision-recall curve (step-wise, ties grouped)."""
    pos = _wsum(w, y)
    if not pos:
        return math.nan
    by_score: dict[float, list[int]] = defaultdict(list)
    for i, s in enumerate(scores):
        by_score[s].append(i)
    tp = fp = ap = 0.0
    for s in sorted(by_score, reverse=True):
        d_tp = sum(w[i] for i in by_score[s] if y[i])
        tp += d_tp
        fp += sum(w[i] for i in by_score[s] if not y[i])
        ap += (d_tp / pos) * (tp / (tp + fp))
    return ap


def reliability(
    probs: Sequence[float], y: Sequence[bool], w: Sequence[float], bins: int = ECE_BINS
) -> list[dict]:
    """Equal-width bins: weighted mean probability, observed rate and weight share."""
    total = sum(w)
    cells: list[list[int]] = [[] for _ in range(bins)]
    for i, p in enumerate(probs):
        cells[min(bins - 1, int(p * bins))].append(i)
    out = []
    for b, idx in enumerate(cells):
        mass = sum(w[i] for i in idx)
        if mass:
            out.append({
                "bin": b,
                "mean_prob": sum(w[i] * probs[i] for i in idx) / mass,
                "observed": sum(w[i] for i in idx if y[i]) / mass,
                "share": mass / total,
                "n": len(idx),
            })  # fmt: skip
    return out


def ece(probs: Sequence[float], y: Sequence[bool], w: Sequence[float]) -> float:
    """Weighted expected calibration error over equal-width bins."""
    return sum(c["share"] * abs(c["mean_prob"] - c["observed"]) for c in reliability(probs, y, w))


def percentile_ci(values: list[float]) -> list[float] | None:
    vals = sorted(v for v in values if not math.isnan(v))
    if not vals:
        return None
    return [vals[int(q * (len(vals) - 1))] for q in CI]


def cluster_bootstrap(
    units: Sequence[Unit],
    stat: Callable[[list[int]], dict[str, float]],
    reps: int = BOOTSTRAP_REPS,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, list[float]]:
    """Draws of `stat(indices)` over resampled clusters, keyed like `stat`'s output."""
    members: dict[str, list[int]] = defaultdict(list)
    for i, u in enumerate(units):
        members[u.cluster].append(i)
    names = sorted(members)
    rng = random.Random(seed)
    draws: dict[str, list[float]] = defaultdict(list)
    for _ in range(reps):
        idx = [i for c in rng.choices(names, k=len(names)) for i in members[c]]
        for k, v in stat(idx).items():
            draws[k].append(v)
    return draws


def screen_stats(
    units: Sequence[Unit], scores: Sequence[float], fwd: Sequence[bool], idx: list[int]
) -> dict[str, float]:
    y = [units[i].y for i in idx]
    w = [units[i].weight for i in idx]
    f = [fwd[i] for i in idx]
    s = [scores[i] for i in idx]
    return {
        "recall": recall(f, y, w),
        "precision": precision(f, y, w),
        "forward_rate": forward_share(f, w),
        "pr_auc": average_precision(s, y, w),
        "prevalence": _wsum(w, y) / sum(w),
    }


def evaluate(units: Sequence[Unit], scores: Sequence[float], fwd: Sequence[bool]) -> dict:
    """Point estimates and 95% cluster-bootstrap CIs for the screen stats."""
    every = list(range(len(units)))
    point = screen_stats(units, scores, fwd, every)
    draws = cluster_bootstrap(units, lambda idx: screen_stats(units, scores, fwd, idx))
    return {k: {"estimate": v, "ci": percentile_ci(draws[k])} for k, v in point.items()}


def _hash(seed: int, key: str) -> str:
    return hashlib.sha256(f"{seed}:{key}".encode()).hexdigest()


def assign_folds(units: Sequence[Unit], k: int = N_FOLDS, seed: int = FOLD_SEED) -> dict[str, int]:
    """Cluster -> fold. Clusters go, largest first (ties in seeded hash order), to the fold
    with the fewest positives so far, then the fewest units, so folds stay balanced."""
    size: dict[str, int] = defaultdict(int)
    pos: dict[str, int] = defaultdict(int)
    for u in units:
        size[u.cluster] += 1
        pos[u.cluster] += u.y
    load = [[0, 0] for _ in range(k)]
    out: dict[str, int] = {}
    for c in sorted(size, key=lambda c: (-size[c], _hash(seed, c))):
        f = min(range(k), key=lambda j: (load[j][0], load[j][1], j))
        out[c] = f
        load[f][0] += pos[c]
        load[f][1] += size[c]
    return out


def oof_forward(
    units: Sequence[Unit], scores: Sequence[float], fold_of: dict[str, int], rate: float
) -> list[bool]:
    """Out-of-fold forwarding: each fold is thresholded at the rate fitted on the others."""
    fwd = [False] * len(units)
    for f in sorted(set(fold_of.values())):
        train = [i for i, u in enumerate(units) if fold_of[u.cluster] != f]
        t = threshold_for_rate([scores[i] for i in train], [units[i].weight for i in train], rate)
        for i, u in enumerate(units):
            if fold_of[u.cluster] == f:
                fwd[i] = scores[i] >= t
    return fwd


def paired_delta(
    units: Sequence[Unit], fwd_a: Sequence[bool], fwd_b: Sequence[bool]
) -> dict[str, float | list[float] | None]:
    """Recall of B minus recall of A on the same units: point, 95% CI and the bootstrap
    share of draws in which B beats A."""

    def stat(idx: list[int]) -> dict[str, float]:
        y = [units[i].y for i in idx]
        w = [units[i].weight for i in idx]
        return {
            "delta": recall([fwd_b[i] for i in idx], y, w) - recall([fwd_a[i] for i in idx], y, w)
        }

    point = stat(list(range(len(units))))["delta"]
    draws = cluster_bootstrap(units, stat)["delta"]
    valid = [d for d in draws if not math.isnan(d)]
    return {
        "delta": point,
        "ci": percentile_ci(valid),
        "p_better": sum(d > 0 for d in valid) / len(valid) if valid else math.nan,
    }
