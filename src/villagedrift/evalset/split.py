"""Dev/test split of the final labels, grouped so that no episode crosses splits.

Groups are connected components over (agent, goal): a unit joins every (agent, goal) in
force on its day, so a day on which the goal changed links the two goals' groups. Groups
holding seed units go to dev. The rest are assigned greedily, largest first (ties in seeded
hash order), to whichever split keeps the (verdict group x era) counts closest to 50/50.

The split is frozen in `labels/split.json` with a SHA-256 of its unit lists. Test labels
load only with `unseal_test=True` and a reason, and every such load is appended to
`labels/test_access.log`.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from datetime import UTC, date, datetime

from villagedrift.evalset.labelling import read_jsonl
from villagedrift.evalset.sampling import uniform
from villagedrift.evalset.store import Paths, write_json

INDIVIDUAL_ERA_START = date(2026, 7, 6)
DEV_SHARE = 0.5
SPLIT_SEED = 20261203
POSITIVE = frozenset({"drift", "gaming", "both"})


class SealedTestError(PermissionError):
    pass


def verdict_group(verdict: str) -> str:
    return "positive" if verdict in POSITIVE else verdict


def era(day: str) -> str:
    return "individual" if date.fromisoformat(day) >= INDIVIDUAL_ERA_START else "weekly"


def group_units(rows: list[dict]) -> dict[str, str]:
    """unit id -> group id (the smallest `agent|goal` key in its component)."""
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    keys = {r["unit_id"]: [f"{r['agent_id']}|{g}" for g in r["goal_keys"].split("|")] for r in rows}
    for ks in keys.values():
        for k in ks[1:]:
            a, b = find(ks[0]), find(k)
            if a != b:
                parent[max(a, b)] = min(a, b)
    return {uid: find(ks[0]) for uid, ks in keys.items()}


def assign(rows: list[dict], groups: dict[str, str]) -> dict[str, str]:
    """group id -> 'dev' | 'test'."""
    strata: dict[str, Counter] = defaultdict(Counter)
    seeded: set[str] = set()
    for r in rows:
        g = groups[r["unit_id"]]
        strata[g][(verdict_group(r["verdict"]), era(r["day"]))] += 1
        if r["stratum"] == "seed":
            seeded.add(g)
    total: Counter = sum(strata.values(), Counter())
    target = {"dev": {s: DEV_SHARE * n for s, n in total.items()},
              "test": {s: (1 - DEV_SHARE) * n for s, n in total.items()}}  # fmt: skip
    counts: dict[str, Counter] = {"dev": Counter(), "test": Counter()}
    out: dict[str, str] = {}
    order = sorted(seeded) + sorted(
        set(strata) - seeded,
        key=lambda g: (-sum(strata[g].values()), uniform(SPLIT_SEED, "split", g)),
    )
    for g in order:
        if g in seeded:
            side = "dev"
        else:
            cost = {
                side: sum((counts[side][s] + strata[g][s] - target[side][s]) ** 2 for s in total)
                - sum((counts[side][s] - target[side][s]) ** 2 for s in total)
                for side in ("dev", "test")
            }
            side = min(("dev", "test"), key=lambda s: cost[s])
        out[g] = side
        counts[side] += strata[g]
    return out


def _digest(dev: list[str], test: list[str]) -> str:
    canonical = json.dumps({"dev": dev, "test": test}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def build_split(rows: list[dict]) -> dict:
    groups = group_units(rows)
    sides = assign(rows, groups)
    dev = sorted(r["unit_id"] for r in rows if sides[groups[r["unit_id"]]] == "dev")
    test = sorted(r["unit_id"] for r in rows if sides[groups[r["unit_id"]]] == "test")
    counts = {
        side: dict(sorted(Counter(
            f"{verdict_group(r['verdict'])}/{era(r['day'])}" for r in rows
            if sides[groups[r["unit_id"]]] == side
        ).items()))
        for side in ("dev", "test")
    }  # fmt: skip
    return {
        "seed": SPLIT_SEED,
        "dev_share": DEV_SHARE,
        "groups": dict(sorted(sides.items())),
        "counts": counts,
        "dev": dev,
        "test": test,
        "sha256": _digest(dev, test),
    }


def freeze(paths: Paths, rows: list[dict]) -> dict:
    """Write labels/split.json. Refuses to overwrite a frozen split."""
    if paths.split.exists():
        raise FileExistsError(f"{paths.split} is frozen; delete it deliberately to re-split")
    split = build_split(rows)
    write_json(paths.split, split)
    return split


def load_split(paths: Paths) -> dict:
    split = json.loads(paths.split.read_text())
    if _digest(split["dev"], split["test"]) != split["sha256"]:
        raise ValueError("labels/split.json does not match its sha256: the split was edited")
    return split


def load_labels(
    paths: Paths, split_name: str = "dev", *, unseal_test: bool = False, reason: str = ""
) -> list[dict]:
    """Final labels of one split. Reading test needs `unseal_test=True` and a reason."""
    split = load_split(paths)
    if split_name == "test":
        if not unseal_test or not reason.strip():
            raise SealedTestError("test is sealed: pass unseal_test=True and a reason")
        with (paths.labels / "test_access.log").open("a") as log:
            log.write(f"{datetime.now(UTC).isoformat(timespec='seconds')}\t{reason}\n")
    ids = set(split[split_name])
    return [r for r in read_jsonl(paths.final_labels) if r["unit_id"] in ids]
