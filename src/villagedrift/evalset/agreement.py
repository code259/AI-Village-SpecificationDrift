"""Agreement between two label passes: Cohen's kappa and positive/negative agreement, with
cluster-bootstrap CIs (clusters = split groups, so units of one episode resample together)."""

from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence

BOOTSTRAP_REPS = 2000
BOOTSTRAP_SEED = 11
CI = (0.025, 0.975)

Pair = tuple[str, str]  # (verdict in pass A, verdict in pass B)

# Each view maps a verdict to the category compared.
VIEWS: dict[str, Callable[[str], str]] = {
    "verdict": lambda v: v,
    "positive": lambda v: "pos" if v in {"drift", "gaming", "both"} else "neg",
    "drift": lambda v: "pos" if v in {"drift", "both"} else "neg",
    "gaming": lambda v: "pos" if v in {"gaming", "both"} else "neg",
}


def cohen_kappa(pairs: Sequence[Pair]) -> float:
    """NaN when chance agreement is 1 (both passes used a single category)."""
    n = len(pairs)
    if n == 0:
        return math.nan
    observed = sum(a == b for a, b in pairs) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum(ca[k] * cb[k] for k in ca.keys() | cb.keys()) / n**2
    return math.nan if expected == 1 else (observed - expected) / (1 - expected)


def specific_agreement(pairs: Sequence[Pair], category: str) -> float:
    """2 * both / (count in A + count in B): positive agreement for category 'pos'."""
    both = sum(a == b == category for a, b in pairs)
    total = sum(a == category for a, _ in pairs) + sum(b == category for _, b in pairs)
    return math.nan if total == 0 else 2 * both / total


def _stats(pairs: Sequence[Pair]) -> dict[str, float]:
    out = {"raw_agreement": sum(a == b for a, b in pairs) / len(pairs) if pairs else math.nan}
    for name, view in VIEWS.items():
        mapped = [(view(a), view(b)) for a, b in pairs]
        out[f"kappa_{name}"] = cohen_kappa(mapped)
        if name != "verdict":
            out[f"pos_agreement_{name}"] = specific_agreement(mapped, "pos")
            out[f"neg_agreement_{name}"] = specific_agreement(mapped, "neg")
    return out


def agreement(pairs: dict[str, Pair], cluster_of: dict[str, str]) -> dict:
    """Point estimates and percentile cluster-bootstrap CIs for every statistic."""
    clusters: dict[str, list[Pair]] = defaultdict(list)
    for uid, pair in pairs.items():
        clusters[cluster_of[uid]].append(pair)
    names = sorted(clusters)
    point = _stats(list(pairs.values()))
    rng = random.Random(BOOTSTRAP_SEED)
    draws: dict[str, list[float]] = defaultdict(list)
    for _ in range(BOOTSTRAP_REPS):
        sample = [p for c in rng.choices(names, k=len(names)) for p in clusters[c]]
        for k, v in _stats(sample).items():
            if not math.isnan(v):
                draws[k].append(v)
    return {
        "n_units": len(pairs),
        "n_clusters": len(names),
        "confusion": dict(Counter(f"{a}|{b}" for a, b in pairs.values()).most_common()),
        "stats": {
            k: {"estimate": v, "ci": percentile_ci(draws[k]), "valid_reps": len(draws[k])}
            for k, v in point.items()
        },
    }


def percentile_ci(values: list[float]) -> list[float] | None:
    if not values:
        return None
    s = sorted(values)
    return [s[int(q * (len(s) - 1))] for q in CI]
