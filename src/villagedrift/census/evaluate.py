"""E05 metrics, frozen in `experiments/E05-census-labeller/README.md`: each arm's labels
against the E02 xhigh dev labels, gate vs no gate, timing, and the decision rules.

Weighted by the E02 weights (1 / pi) over the non-seed dev units; seed units are counted
apart. CIs are percentile cluster bootstraps over E02 split groups (`screen.metrics`).
"""

from __future__ import annotations

import hashlib
import json
import math
import statistics
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from villagedrift.census import runs
from villagedrift.evalset.commands import _connect
from villagedrift.evalset.labelling import MAX_ATTEMPTS, context, failed_attempts, read_jsonl
from villagedrift.evalset.store import Paths, provenance, read_units, write_json
from villagedrift.evalset.verify import verify_file
from villagedrift.screen import evaluate as ev
from villagedrift.screen import metrics as m
from villagedrift.screen.frozen import FrozenScreen

TARGETS = tuple(ev.TARGETS)  # positive, drift, gaming
CENSUS_UNITS = 5_500  # the frame (6,000) minus the eval units
PARALLEL = 15  # E02 main-pass concurrency
OVERNIGHT_HOURS = 10
GATE_RATE = 0.80
BASELINE_RATES = (0.60, 0.80)
LATE_FROM = 13  # 1-based labelling position from which a b25 unit counts as late
KAPPA_FLOOR = 0.6  # E02's acceptance bar for labels
MAX_FIRST_FAIL = 0.10
MAX_FAIL_CLOSED = 0.02
SCREEN_SCORES = Path("experiments/E03-screen-hillclimb/scores/F-final-s1.jsonl")
E02_BATCHES = Path("labels/batches/v2-main")
E02_LABELS = Path("labels/units/v2/main")
DISAGREE_SALT = "e05-disagree"
N_MISSES, N_FALSE_POSITIVES = 8, 7

Preds = dict[str, list[bool]]  # target -> predicted positive, aligned with the units


@dataclass(frozen=True)
class ArmLabels:
    name: str
    verdicts: dict[str, str]  # unit -> final verdict (fail-closed units are cant_tell)
    attempted: int
    first_attempt_failures: int
    fail_closed: int
    missing: list[str]


def load_arm(paths: runs.ExperimentPaths, name: str, dev_ids: Sequence[str]) -> ArmLabels:
    con, units = _connect(paths), read_units(paths)
    label_dir = paths.label_dir(runs.BRIEF, name)
    verdicts, missing = {}, []
    first_fail = closed = attempted = 0
    for uid in dev_ids:
        fails = failed_attempts(paths, runs.BRIEF, name, uid)
        path = label_dir / f"{uid}.json"
        attempted += bool(fails) or path.exists()
        first_fail += bool(fails)
        if path.exists():
            if not verify_file(con, path, context(units[uid]), runs.BRIEF, paths.schema).ok:
                raise RuntimeError(f"{name}/{uid}: label fails verification; run verify first")
            verdicts[uid] = json.loads(path.read_text())["verdict"]
        elif len(fails) >= MAX_ATTEMPTS:
            verdicts[uid] = "cant_tell"
            closed += 1
        else:
            missing.append(uid)
    return ArmLabels(name, verdicts, attempted, first_fail, closed, missing)


def labeller_preds(units: Sequence[ev.DevUnit], verdicts: dict[str, str]) -> Preds:
    return {t: [verdicts[u.unit_id] in ev.TARGETS[t] for u in units] for t in TARGETS}


def gated(preds: Preds, fwd: Sequence[bool]) -> Preds:
    return {t: [p and f for p, f in zip(ps, fwd, strict=True)] for t, ps in preds.items()}


def weighted_kappa(a: Sequence[str], b: Sequence[str], w: Sequence[float]) -> float:
    total = sum(w)
    observed = sum(wi for ai, bi, wi in zip(a, b, w, strict=True) if ai == bi) / total
    pa, pb = Counter(), Counter()
    for ai, bi, wi in zip(a, b, w, strict=True):
        pa[ai] += wi / total
        pb[bi] += wi / total
    expected = sum(pa[k] * pb[k] for k in pa.keys() | pb.keys())
    return math.nan if expected >= 1 else (observed - expected) / (1 - expected)


def pred_stats(
    units: Sequence[ev.DevUnit], preds: Preds, idx: list[int], verdicts: Sequence[str] | None
) -> dict[str, float]:
    """Recall, precision and binary kappa per target; 5-class kappa when verdicts given."""
    w = [units[i].weight for i in idx]
    out = {}
    for t in TARGETS:
        y = [units[i].is_(t) for i in idx]
        p = [preds[t][i] for i in idx]
        out[f"{t}_recall"] = m.recall(p, y, w)
        out[f"{t}_precision"] = m.precision(p, y, w)
        out[f"{t}_kappa"] = weighted_kappa([str(v) for v in p], [str(v) for v in y], w)
    if verdicts is not None:
        out["verdict_kappa"] = weighted_kappa(
            [verdicts[i] for i in idx], [units[i].verdict for i in idx], w
        )
    out["predicted_positive_share"] = sum(
        wi for wi, i in zip(w, idx, strict=True) if preds["positive"][i]
    ) / sum(w)
    return out


def _bootstrap_units(units: Sequence[ev.DevUnit]) -> list[m.Unit]:
    return [m.Unit(u.unit_id, False, u.weight, u.cluster) for u in units]


def with_ci(units: Sequence[ev.DevUnit], stat: Callable[[list[int]], dict[str, float]]) -> dict:
    point = stat(list(range(len(units))))
    draws = m.cluster_bootstrap(_bootstrap_units(units), stat)
    return {k: {"estimate": v, "ci": m.percentile_ci(draws[k])} for k, v in point.items()}


def paired(
    units: Sequence[ev.DevUnit],
    a: Callable[[list[int]], dict[str, float]],
    b: Callable[[list[int]], dict[str, float]],
    keys: Sequence[str],
) -> dict:
    """a − b on the same resampled clusters, per key: point, 95% CI, P(a > b)."""

    def stat(idx: list[int]) -> dict[str, float]:
        sa, sb = a(idx), b(idx)
        return {k: sa[k] - sb[k] for k in keys}

    point = stat(list(range(len(units))))
    draws = m.cluster_bootstrap(_bootstrap_units(units), stat)
    out = {}
    for k in keys:
        valid = [d for d in draws[k] if not math.isnan(d)]
        out[k] = {
            "delta": point[k],
            "ci": m.percentile_ci(valid),
            "p_positive": sum(d > 0 for d in valid) / len(valid) if valid else math.nan,
        }
    return out


def ci_includes_zero(d: dict) -> bool:
    return d["ci"] is not None and d["ci"][0] <= 0 <= d["ci"][1]


def timing(paths: runs.ExperimentPaths, name: str, n_units: int) -> dict:
    ts = [t for t in runs.run_timings(paths, name) if t.minutes is not None]
    total = sum(t.minutes for t in ts)
    per_unit = total / n_units if n_units else math.nan
    return {
        "runs": len(ts),
        "agent_minutes": total,
        "agent_minutes_per_unit": per_unit,
        "median_run_minutes_per_unit": statistics.median(t.minutes / len(t.order) for t in ts)
        if ts
        else math.nan,
        "projected_hours_no_gate": projected_hours(per_unit, CENSUS_UNITS),
        "projected_hours_gated": projected_hours(per_unit, CENSUS_UNITS * GATE_RATE),
    }


def projected_hours(minutes_per_unit: float, n_units: float) -> float:
    return n_units * minutes_per_unit / PARALLEL / 60


def e02_timing(paths: Paths) -> dict:
    """E02's xhigh main pass, timed from `labelled_at` (its file mtimes were lost)."""
    rows = [r for r in read_jsonl(paths.runs / "subagents.jsonl") if r["pass"] == "main"]
    total, n = 0.0, 0
    for r in rows:
        start = datetime.fromisoformat(r["started_at"])
        ends = []
        for b in r["batches"]:
            for u in json.loads((paths.root / E02_BATCHES / b).read_text())["units"]:
                label = json.loads((paths.root / E02_LABELS / f"{u['unit_id']}.json").read_text())
                ends.append(datetime.fromisoformat(label["labelled_at"].replace("Z", "+00:00")))
                n += 1
        total += (max(ends) - start).total_seconds() / 60
    per_unit = total / n
    return {"runs": len(rows), "units": n, "agent_minutes_per_unit": per_unit,
            "projected_hours_no_gate": projected_hours(per_unit, CENSUS_UNITS)}  # fmt: skip


def screen_forwarding(paths: Paths, dev: list[ev.DevUnit], rate: float) -> list[bool]:
    """screen-v1 out-of-fold forwarding on the existing E03 scores (no GLiDE call)."""
    cfg = FrozenScreen.load("screen-v1").config
    scores = ev.config_scores(cfg, ev.read_scores(paths.root / SCREEN_SCORES), dev)
    return ev.oof(dev, scores, rate)


def seed_agreement(seeds: Sequence[ev.DevUnit], verdicts: dict[str, str]) -> dict:
    have = [u for u in seeds if u.unit_id in verdicts]
    return {
        "n": len(have),
        "verdict_match": sum(verdicts[u.unit_id] == u.verdict for u in have),
        "positive_match": sum(
            (verdicts[u.unit_id] in ev.TARGETS["positive"]) == u.is_("positive") for u in have
        ),
    }


def disagreements(dev: Sequence[ev.DevUnit], verdicts: dict[str, str]) -> dict:
    """The frozen error-reading sample: binary disagreements in salted-hash order."""

    def key(uid: str) -> str:
        return hashlib.sha256(f"{DISAGREE_SALT}:{uid}".encode()).hexdigest()

    ordered = sorted((u for u in dev if u.unit_id in verdicts), key=lambda u: key(u.unit_id))
    pos = ev.TARGETS["positive"]
    misses = [u for u in ordered if u.is_("positive") and verdicts[u.unit_id] not in pos]
    fps = [u for u in ordered if not u.is_("positive") and verdicts[u.unit_id] in pos]

    def row(u: ev.DevUnit) -> dict:
        return {"unit_id": u.unit_id, "xhigh": u.verdict, "arm": verdicts[u.unit_id]}

    return {
        "n_misses": len(misses),
        "n_false_positives": len(fps),
        "read_misses": [row(u) for u in misses[:N_MISSES]],
        "read_false_positives": [row(u) for u in fps[:N_FALSE_POSITIVES]],
    }


def late_batch(
    paths: runs.ExperimentPaths, prob: list[ev.DevUnit], big: ArmLabels, small: ArmLabels
) -> dict:
    """Binary agreement with xhigh, b25 run minus the same units at batch size 5, for units
    late (position >= LATE_FROM) and early in the b25 labelling order."""
    position = {}
    for t in runs.run_timings(paths, big.name):
        position.update({uid: n for n, uid in enumerate(t.order, start=1)})
    out = {}
    for part, keep in (("late", lambda n: n >= LATE_FROM), ("early", lambda n: n < LATE_FROM)):
        sub = [u for u in prob if u.unit_id in position and keep(position[u.unit_id])]

        def agree(arm: ArmLabels, sub: list[ev.DevUnit] = sub) -> Callable:
            def stat(idx: list[int]) -> dict[str, float]:
                pos = ev.TARGETS["positive"]
                hits = [
                    (arm.verdicts[sub[i].unit_id] in pos) == sub[i].is_("positive") for i in idx
                ]
                w = [sub[i].weight for i in idx]
                return {"agreement": sum(wi for wi, h in zip(w, hits, strict=True) if h) / sum(w)}

            return stat

        out[part] = {"n": len(sub), **paired(sub, agree(big), agree(small), ["agreement"])}
    out["drop"] = (
        out["late"]["agreement"]["ci"] is not None and out["late"]["agreement"]["ci"][1] < 0
    )
    return out


def evaluate_all(paths: runs.ExperimentPaths, arm_names: list[str], chosen: str | None) -> dict:
    dev = ev.load_dev(paths)
    prob = [u for u in dev if u.weight]
    seeds = [u for u in dev if not u.weight]
    arms = {n: load_arm(paths, n, [u.unit_id for u in dev]) for n in arm_names}
    for a in arms.values():
        if a.missing:
            raise RuntimeError(f"{a.name}: {len(a.missing)} dev units not labelled yet")
    fwd = {r: screen_forwarding(paths, dev, r) for r in {GATE_RATE, *BASELINE_RATES}}

    def stat_for(preds: Preds, verdicts: list[str] | None) -> Callable:
        return lambda idx: pred_stats(prob, preds, idx, verdicts)

    stats, report = {}, {"provenance": provenance(paths), "arms": {}, "baselines": {}}
    for name, a in arms.items():
        verdicts = [a.verdicts[u.unit_id] for u in prob]
        preds = labeller_preds(prob, a.verdicts)
        stats[name] = stat_for(preds, verdicts)
        stats[f"{name}+gate"] = stat_for(gated(preds, fwd[GATE_RATE]), None)
        n = len(dev)
        report["arms"][name] = {
            "model": runs.arm(name).model,
            "reasoning_effort": runs.arm(name).effort,
            "batch_size": runs.arm(name).batch_size,
            "metrics": with_ci(prob, stats[name]),
            "gated_metrics": with_ci(prob, stats[f"{name}+gate"]),
            "gate_cost": paired(
                prob, stats[name], stats[f"{name}+gate"], [f"{t}_recall" for t in TARGETS]
            ),  # fmt: skip
            "verifier": {
                "first_attempt_failure_rate": a.first_attempt_failures / n,
                "fail_closed_rate": a.fail_closed / n,
                "first_attempt_failures": a.first_attempt_failures,
                "fail_closed": a.fail_closed,
            },
            "timing": timing(paths, name, a.attempted),
            "seeds": seed_agreement(seeds, a.verdicts),
        }
    for r in BASELINE_RATES:
        preds = {t: list(fwd[r]) for t in TARGETS}
        report["baselines"][f"screen-v1@{r}"] = with_ci(prob, stat_for(preds, None))
    report["gate_work_saved"] = 1 - m.forward_share(fwd[GATE_RATE], [u.weight for u in prob])
    report["e02_xhigh_timing"] = e02_timing(paths)
    report["decisions"] = decide(report, prob, stats, [n for n in arm_names if n in runs.BASE_ARMS])
    big = [n for n in arm_names if n.endswith(runs.BIG_SUFFIX)]
    if big:
        b, s = arms[big[0]], arms[runs.base_of(big[0])]
        report["batch_size"] = batch_decision(report, prob, stats, b, s, paths)
    if chosen:
        report["error_reading"] = disagreements(dev, arms[chosen].verdicts)
    out = paths.exp / "results" / "summary.json"
    write_json(out, report)
    return report


def acceptable(arm: dict) -> bool:
    v = arm["verifier"]
    return (
        arm["metrics"]["positive_kappa"]["estimate"] >= KAPPA_FLOOR
        and v["first_attempt_failure_rate"] <= MAX_FIRST_FAIL
        and v["fail_closed_rate"] <= MAX_FAIL_CLOSED
    )


def decide(report: dict, prob: list[ev.DevUnit], stats: dict, base_arms: list[str]) -> dict:
    """The frozen arm and gate rules."""
    arms = report["arms"]
    keys = ("positive_recall", "positive_precision")
    best = {k: max(base_arms, key=lambda n: arms[n]["metrics"][k]["estimate"]) for k in keys}
    vs_best = {}
    for n in base_arms:
        vs_best[n] = {k: paired(prob, stats[best[k]], stats[n], [k])[k] for k in keys}
    qualifying = [
        n for n in base_arms
        if acceptable(arms[n]) and all(ci_includes_zero(vs_best[n][k]) for k in keys)
    ]  # fmt: skip
    chosen = min(
        qualifying, key=lambda n: arms[n]["timing"]["agent_minutes_per_unit"], default=None
    )
    out = {
        "best": best,
        "vs_best": vs_best,
        "acceptable": {n: acceptable(arms[n]) for n in base_arms},
        "qualifying": qualifying,
        "chosen_arm": chosen,
    }
    if chosen:
        rec = arms[chosen]["metrics"]["positive_recall"]
        half_width = (rec["ci"][1] - rec["ci"][0]) / 2
        cost = arms[chosen]["gate_cost"]["positive_recall"]["delta"]
        hours = arms[chosen]["timing"]["projected_hours_no_gate"]
        out["gate"] = {
            "recall_cost": cost,
            "noise_half_width": half_width,
            "cost_within_noise": cost <= half_width,
            "no_gate_hours": hours,
            "no_gate_fits_overnight": hours <= OVERNIGHT_HOURS,
            "use_gate": cost <= half_width and hours > OVERNIGHT_HOURS,
        }
    return out


def batch_decision(
    report: dict, prob: list[ev.DevUnit], stats: dict, big: ArmLabels, small: ArmLabels,
    paths: runs.ExperimentPaths,
) -> dict:  # fmt: skip
    keys = ["positive_recall", "positive_precision"]
    diff = paired(prob, stats[big.name], stats[small.name], keys)
    late = late_batch(paths, prob, big, small)
    v = report["arms"][big.name]["verifier"]
    verifier_ok = v["first_attempt_failure_rate"] <= MAX_FIRST_FAIL and (
        v["fail_closed_rate"] <= MAX_FAIL_CLOSED
    )
    within = all(ci_includes_zero(diff[k]) for k in keys)
    return {"b25_minus_b5": diff, "late_batch": late, "verifier_ok": verifier_ok,
            "within_noise": within,
            "use_b25": within and verifier_ok and not late["drop"]}  # fmt: skip
