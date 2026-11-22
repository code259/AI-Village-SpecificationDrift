import json
import math
from collections import Counter

import pytest

from villagedrift.evalset.agreement import agreement, cohen_kappa, specific_agreement
from villagedrift.evalset.approval import (
    allocate,
    approval_rates,
    draw_items,
    exact_ci,
    item_review_summary,
    sample_rows,
)
from villagedrift.evalset.split import (
    SealedTestError,
    build_split,
    freeze,
    group_units,
    load_labels,
    load_split,
)
from villagedrift.evalset.store import Paths


def row(uid, agent, goals, verdict="neither", day="2026-08-01", stratum="random", pi="0.1"):
    return {"unit_id": uid, "agent_id": agent, "goal_keys": "|".join(goals), "verdict": verdict,
            "day": day, "stratum": stratum, "pi": pi}  # fmt: skip


# --- split ------------------------------------------------------------------------------


def test_groups_join_goals_linked_by_a_day():
    rows = [
        row("u1", "a", ["g1"]),
        row("u2", "a", ["g1", "g2"]),  # a goal change that day links g1 and g2
        row("u3", "a", ["g2"]),
        row("u4", "a", ["g3"]),
        row("u5", "b", ["g1"]),  # same goal, other agent: separate group
    ]
    g = group_units(rows)
    assert g["u1"] == g["u2"] == g["u3"]
    assert len({g["u1"], g["u4"], g["u5"]}) == 3


def synthetic_labels() -> list[dict]:
    rows = []
    for a in range(30):
        verdict = "drift" if a % 5 == 0 else ("cant_tell" if a % 7 == 0 else "neither")
        day = "2026-08-01" if a % 2 else "2025-08-01"
        for d in range(1 + a % 3):
            rows.append(row(f"u{a}-{d}", f"agent{a}", [f"g{a}"], verdict, day))
    rows.append(row("seed-1", "agent0", ["g0"], "gaming", stratum="seed", pi=""))
    return rows


def test_split_keeps_groups_whole_sends_seeds_to_dev_and_balances():
    rows = synthetic_labels()
    split = build_split(rows)
    groups = group_units(rows)
    side = {uid: "dev" for uid in split["dev"]} | {uid: "test" for uid in split["test"]}
    by_group: dict[str, set[str]] = {}
    for uid, g in groups.items():
        by_group.setdefault(g, set()).add(side[uid])
    assert all(len(s) == 1 for s in by_group.values())
    assert side["seed-1"] == "dev" and side["u0-0"] == "dev"  # same group as the seed
    pos = Counter(side[r["unit_id"]] for r in rows if r["verdict"] in {"drift", "gaming"})
    assert abs(pos["dev"] - pos["test"]) <= 3
    assert build_split(list(reversed(rows))) == split  # order-independent


def test_frozen_split_is_hash_checked_and_test_is_sealed(tmp_path):
    paths = Paths(tmp_path)
    rows = synthetic_labels()
    paths.labels.mkdir()
    paths.final_labels.write_text("".join(json.dumps(r) + "\n" for r in rows))
    split = freeze(paths, rows)
    with pytest.raises(FileExistsError):
        freeze(paths, rows)
    assert {r["unit_id"] for r in load_labels(paths, "dev")} == set(split["dev"])
    with pytest.raises(SealedTestError):
        load_labels(paths, "test")
    test = load_labels(paths, "test", unseal_test=True, reason="unit test")
    assert {r["unit_id"] for r in test} == set(split["test"])
    assert "unit test" in (paths.labels / "test_access.log").read_text()
    tampered = json.loads(paths.split.read_text())
    tampered["test"] = tampered["test"][1:]
    paths.split.write_text(json.dumps(tampered))
    with pytest.raises(ValueError, match="sha256"):
        load_split(paths)


# --- agreement --------------------------------------------------------------------------


def test_kappa_known_values():
    assert cohen_kappa([("a", "a"), ("b", "b")]) == 1.0
    assert cohen_kappa([("a", "b"), ("b", "a")]) == -1.0
    assert math.isnan(cohen_kappa([("a", "a"), ("a", "a")]))
    # 2x2 table [[20, 5], [10, 15]]: po = .7, pe = .5, kappa = .4
    pairs = [("p", "p")] * 20 + [("p", "n")] * 5 + [("n", "p")] * 10 + [("n", "n")] * 15
    assert cohen_kappa(pairs) == pytest.approx(0.4)
    assert specific_agreement(pairs, "p") == pytest.approx(40 / 55)


def test_agreement_views_and_bootstrap():
    pairs = {f"u{i}": ("drift", "drift") for i in range(10)}
    pairs |= {f"v{i}": ("neither", "neither") for i in range(10)}
    pairs["w"] = ("both", "gaming")
    clusters = {uid: uid[0] for uid in pairs}
    res = agreement(pairs, clusters)
    assert res["n_units"] == 21 and res["n_clusters"] == 3
    assert res["stats"]["kappa_positive"]["estimate"] == 1.0
    assert res["stats"]["kappa_verdict"]["estimate"] < 1.0
    lo, hi = res["stats"]["kappa_verdict"]["ci"]
    assert lo <= res["stats"]["kappa_verdict"]["estimate"] <= hi


# --- approval ---------------------------------------------------------------------------


def label_set() -> list[dict]:
    rows = [row(f"n{i}", "a", ["g"], "neither") for i in range(200)]
    rows += [row(f"p{i}", "b", ["g"], "drift", day="2025-09-01") for i in range(30)]
    rows += [row(f"c{i}", "c", ["g"], "cant_tell") for i in range(20)]
    rows += [row(f"s{i}", "d", ["g"], "gaming", stratum="seed", pi="") for i in range(5)]
    return rows


def test_allocation_oversamples_positives_and_covers_cells():
    alloc = allocate(label_set(), total=50)
    assert sum(alloc.values()) == 50
    by_group = Counter()
    for cell, n in alloc.items():
        by_group[cell[0]] += n
        assert n >= 1
    assert by_group == {"positive": 25, "neither": 18, "cant_tell": 7}


def test_draw_items_weights_reweight_to_the_label_set():
    rows = label_set()
    items = draw_items(rows, total=50)
    assert len({it.row["unit_id"] for it in items}) == 50
    assert sum(it.weight for it in items) == pytest.approx(len(rows))


def test_approval_rate_reweights_and_handles_unsure():
    items = sample_rows(draw_items(label_set(), total=50))
    decisions = {it["unit_id"]: "approve" for it in items}
    rejected = [it["unit_id"] for it in items if it["verdict_group"] == "neither"][:3]
    decisions |= dict.fromkeys(rejected, "reject")
    unsure = next(it["unit_id"] for it in items if it["verdict_group"] == "positive")
    decisions[unsure] = "unsure"
    rates = approval_rates(items, decisions)
    excl = rates["labelset_unsure_excluded"]["estimate"]
    rej = rates["labelset_unsure_as_reject"]["estimate"]
    # neither: 200 labels, 18 sampled, 3 rejected -> 1 - 3/18 of 200 labels rejected-weighted
    assert rej < excl < 1
    lo, hi = rates["labelset_unsure_excluded"]["ci"]
    assert lo <= excl <= hi
    assert rates["counts"] == {"approve": 46, "reject": 3, "unsure": 1, "missing": 0}
    assert rates["by_verdict_group_unsure_excluded"]["positive"] == 1.0


def test_exact_ci_matches_clopper_pearson():
    assert exact_ci(10, 10) == pytest.approx([0.025 ** (1 / 10), 1.0], abs=1e-9)
    assert exact_ci(0, 10) == pytest.approx([0.0, 1 - 0.025 ** (1 / 10)], abs=1e-9)
    lo, hi = exact_ci(5, 10)  # published values for 5/10
    assert (lo, hi) == pytest.approx((0.1871, 0.8129), abs=1e-4)


def test_item_review_summary_counts_only_reviewed_items():
    items = sample_rows(draw_items(label_set(), total=50))
    decisions = {it["unit_id"]: "approve" for it in items}
    reviewed = {it["unit_id"] for it in items[:10]}
    decisions[items[0]["unit_id"]] = "unsure"
    decisions[items[20]["unit_id"]] = "reject"  # not reviewed one by one: ignored
    s = item_review_summary(items, decisions, reviewed)
    assert (s["n"], s["approve"], s["unsure"], s["reject"]) == (10, 9, 1, 0)
    assert s["rate_unsure_excluded"] == 1.0
    assert s["exact_ci"] == pytest.approx(exact_ci(9, 9))
