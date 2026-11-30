"""Linear probability models with one set of absorbed fixed effects, and a numpy cluster bootstrap.

`within` demeans y and X inside each group (e.g. goal x day cells) and solves least squares on
what is left, so coefficients compare rows that share a group. Groups with one row carry no
information and are dropped.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from villagedrift.screen.metrics import BOOTSTRAP_REPS, BOOTSTRAP_SEED

VARIATION_TOL = 1e-9  # a demeaned column summing to less than this has no within-group variation


def demean(m: np.ndarray, groups: np.ndarray) -> np.ndarray:
    """Columns of `m` minus their group means (groups: integer codes)."""
    n = groups.max() + 1
    sums = np.zeros((n, *m.shape[1:]))
    np.add.at(sums, groups, m)
    counts = np.bincount(groups, minlength=n).reshape(-1, *([1] * (m.ndim - 1)))
    return m - (sums / np.maximum(counts, 1))[groups]


def multi_row(groups: np.ndarray) -> np.ndarray:
    """Mask of rows whose group has at least two rows."""
    return np.bincount(groups)[groups] > 1


def within(y: np.ndarray, x: np.ndarray, groups: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Least-squares coefficients of y on x after absorbing group fixed effects (min-norm when
    x is rank deficient), and a mask of the x columns that vary within some group (the others
    are not estimated and get NaN)."""
    keep = multi_row(groups)
    _, g = np.unique(groups[keep], return_inverse=True)
    xd = demean(x[keep], g)
    coef, *_ = np.linalg.lstsq(xd, demean(y[keep], g), rcond=None)
    varies = np.abs(xd).sum(axis=0) > VARIATION_TOL
    coef[~varies] = np.nan
    return coef, varies


def connected(items: np.ndarray, groups: np.ndarray) -> np.ndarray:
    """Item codes in the largest set linked by sharing a group (union-find over groups)."""
    parent = list(range(items.max() + 1))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first: dict[int, int] = {}
    for item, group in zip(items.tolist(), groups.tolist(), strict=True):
        if group in first:
            parent[find(item)] = find(first[group])
        else:
            first[group] = item
    linked = sorted(set(items.tolist()))
    roots = np.array([find(i) for i in linked])
    sizes = {r: int((roots == r).sum()) for r in set(roots.tolist())}
    biggest = max(sizes, key=lambda r: (sizes[r], -r))
    return np.array(sorted(i for i, r in zip(linked, roots, strict=True) if r == biggest))


def cluster_draws(
    clusters: np.ndarray,
    stat: Callable[[np.ndarray], np.ndarray],
    reps: int = BOOTSTRAP_REPS,
    seed: int = BOOTSTRAP_SEED,
) -> np.ndarray:
    """`stat(row indices)` over resampled clusters: an array of shape (reps, *stat shape)."""
    order = np.argsort(clusters, kind="stable")
    bounds = np.flatnonzero(np.diff(clusters[order])) + 1
    members = np.split(order, bounds)
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(reps):
        pick = rng.integers(0, len(members), len(members))
        out.append(stat(np.concatenate([members[i] for i in pick])))
    return np.array(out)


def ci(draws: np.ndarray, alpha: float = 0.05) -> np.ndarray:
    """Percentile interval along the first axis, ignoring NaN draws: shape (2, ...)."""
    return np.nanquantile(draws, [alpha / 2, 1 - alpha / 2], axis=0)
