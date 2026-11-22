"""Population prevalence of drift and gaming among agent-days.

Hajek estimate sum(y / pi) / sum(1 / pi) over probability units (seed units have no pi and
are left out), overall and by era. CIs come from a cluster bootstrap over split groups, so
the units of one agent x goal episode resample together.
"""

from __future__ import annotations

import random
from collections import defaultdict

from villagedrift.evalset.agreement import BOOTSTRAP_REPS, VIEWS, percentile_ci
from villagedrift.evalset.split import era, group_units

BOOTSTRAP_SEED = 19
KINDS = ("positive", "drift", "gaming")


def _hajek(rows: list[dict], kind: str) -> float | None:
    view = VIEWS[kind]
    den = sum(1 / float(r["pi"]) for r in rows)
    num = sum(1 / float(r["pi"]) for r in rows if view(r["verdict"]) == "pos")
    return num / den if den else None


def _estimates(rows: list[dict]) -> dict[str, float | None]:
    out = {}
    for scope in ("all", "weekly", "individual"):
        subset = rows if scope == "all" else [r for r in rows if era(r["day"]) == scope]
        for kind in KINDS:
            out[f"{scope}/{kind}"] = _hajek(subset, kind)
    return out


def prevalence(rows: list[dict]) -> dict:
    """Weighted prevalence by era and kind, with 95% cluster-bootstrap CIs."""
    prob = [r for r in rows if r["pi"] not in (None, "")]
    cluster_of = group_units(prob)
    clusters: dict[str, list[dict]] = defaultdict(list)
    for r in prob:
        clusters[cluster_of[r["unit_id"]]].append(r)
    names = sorted(clusters)
    rng = random.Random(BOOTSTRAP_SEED)
    draws: dict[str, list[float]] = defaultdict(list)
    for _ in range(BOOTSTRAP_REPS):
        sample = [r for c in rng.choices(names, k=len(names)) for r in clusters[c]]
        for k, v in _estimates(sample).items():
            if v is not None:
                draws[k].append(v)
    return {
        "n_units": len(prob),
        "n_clusters": len(names),
        "n_by_era": {e: sum(era(r["day"]) == e for r in prob) for e in ("weekly", "individual")},
        "estimates": {
            k: {"estimate": v, "ci": percentile_ci(draws[k])} for k, v in _estimates(prob).items()
        },
    }
