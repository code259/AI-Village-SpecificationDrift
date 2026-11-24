"""E06 metrics, frozen in `experiments/E06-pipeline-calibration/README.md`: the re-check (B),
the Claude confirm arms (C, exploratory: stopped by usage limits), the exclusion checks (D),
the end-to-end pipeline (H), and the 30-way scale wave and E07 projection (I).

Every stage is expressed as a verdict per dev unit (`drift | gaming | both | neither |
cant_tell`) and scored against the E02 xhigh labels with E05's weighted metrics and cluster
bootstrap (`census.evaluate`). Seed units are left out of weighted metrics and counted apart.
"""

from __future__ import annotations

import json
import math
import statistics
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from villagedrift.census import controls, dispatch
from villagedrift.census import evaluate as e5
from villagedrift.census.dispatch import Context
from villagedrift.census.exclusions import CHECKS, final_kinds
from villagedrift.census.pipeline import connection
from villagedrift.census.units import hash_order, read_label, tier_entries
from villagedrift.evalset.labelling import POSITIVE_VERDICTS, failed_attempts
from villagedrift.evalset.store import provenance, write_json
from villagedrift.screen import evaluate as ev
from villagedrift.screen import metrics as m

Verdicts = dict[str, str]  # unit -> verdict
KIND_VERDICT = {
    frozenset(): "neither",
    frozenset({"drift"}): "drift",
    frozenset({"gaming"}): "gaming",
    frozenset({"drift", "gaming"}): "both",
}
NEW_CENSUS_UNITS = 5_750  # the 6,000-unit frame minus the 250 dev units reused from E05
E05_MINUTES_PER_UNIT = 1.42  # sol-medium at 15 in flight (E05 results)
CONTROL_SAMPLE = 300  # units per Sol control in E07
PARALLEL = (30, 15)


def verdict_of(kinds: set[str]) -> str:
    return KIND_VERDICT[frozenset(kinds)]


def kinds_of(verdict: str) -> set[str]:
    return {k for k in ("drift", "gaming") if verdict in ev.TARGETS[k]}


def tier_verdicts(ctx: Context, tier: str) -> Verdicts:
    """Each unit's verdict in a tier (own file or reused); fail-closed units are absent."""
    t = ctx.pipeline.tier(tier)
    out = {}
    for entry in tier_entries(ctx.paths, ctx.pipeline, t):
        label = read_label(ctx.paths, t, entry["unit_id"])
        if label is not None:
            out[entry["unit_id"]] = label["verdict"]
    return out


def scored(units: Sequence[ev.DevUnit], verdicts: Verdicts) -> dict:
    """Recall, precision, kappa (positive, drift, gaming, 5-class) with CIs."""
    preds = e5.labeller_preds(units, verdicts)
    v = [verdicts[u.unit_id] for u in units]
    return e5.with_ci(list(units), lambda idx: e5.pred_stats(list(units), preds, idx, v))


def stat_fn(units: Sequence[ev.DevUnit], verdicts: Verdicts) -> Callable:
    preds = e5.labeller_preds(units, verdicts)
    v = [verdicts[u.unit_id] for u in units]
    return lambda idx: e5.pred_stats(list(units), preds, idx, v)


def complete(units: Sequence[ev.DevUnit], verdicts: Verdicts) -> Verdicts:
    """Units without a verdict (fail-closed, or never sent to the tier) are `neither`."""
    return {u.unit_id: verdicts.get(u.unit_id, "neither") for u in units}


@dataclass(frozen=True)
class Dev:
    prob: list[ev.DevUnit]  # weighted, non-seed
    seeds: list[ev.DevUnit]

    @property
    def all(self) -> list[ev.DevUnit]:
        return self.prob + self.seeds


def load(ctx: Context) -> Dev:
    dev = ev.load_dev(ctx.paths)
    return Dev([u for u in dev if u.weight], [u for u in dev if not u.weight])


def seed_counts(seeds: Sequence[ev.DevUnit], verdicts: Verdicts) -> dict:
    return e5.seed_agreement(seeds, verdicts)


def minutes(ctx: Context, tier: str) -> float | None:
    sub = Context(ctx.paths, ctx.pipeline, ctx.pipeline.tier(tier), ctx.units, ctx.verify)
    return dispatch.status(sub, dispatch.now_utc())["agent_minutes_per_unit"]


def verifier_counts(ctx: Context, tier: str) -> dict:
    sub = Context(ctx.paths, ctx.pipeline, ctx.pipeline.tier(tier), ctx.units, ctx.verify)
    st = dispatch.status(sub, dispatch.now_utc())
    first = sum(1 for e in sub.entries()
                if failed_attempts(ctx.paths, sub.tier.brief, tier, e["unit_id"]))  # fmt: skip
    return {"units": st["units"], "first_attempt_failures": first,
            "fail_closed": st["fail_closed"], "infra_failures": st["infra_failures"]}  # fmt: skip


# ---- B: the re-check ---------------------------------------------------------------


def after_recheck(sol: Verdicts, recheck: Verdicts) -> Verdicts:
    """Sol's verdict, replaced by the re-check's where the re-check called it positive."""
    return {u: recheck[u] if recheck.get(u) in POSITIVE_VERDICTS else v for u, v in sol.items()}


def recheck_report(ctx: Context, dev: Dev, sol_tier: str, recheck_tier: str) -> dict:
    sol = complete(dev.all, tier_verdicts(ctx, sol_tier))
    recheck = tier_verdicts(ctx, recheck_tier)
    after = after_recheck(sol, recheck)
    rechecked = [u for u in dev.prob if u.unit_id in recheck]
    gain = e5.paired(dev.prob, stat_fn(dev.prob, after), stat_fn(dev.prob, sol),
                     [f"{t}_recall" for t in e5.TARGETS] + ["positive_precision"])  # fmt: skip
    agree = _binary_agreement(rechecked, recheck)
    return {
        "n_rechecked": len(recheck),
        "n_rechecked_non_seed": len(rechecked),
        "recheck_positive": sum(v in POSITIVE_VERDICTS for v in recheck.values()),
        "sol": scored(dev.prob, sol),
        "sol_plus_recheck": scored(dev.prob, after),
        "gain": gain,
        "recheck_vs_xhigh_on_rechecked": {
            "agreement": agree, "metrics": scored(rechecked, complete(rechecked, recheck))},
        "seeds": {"sol": seed_counts(dev.seeds, sol), "after": seed_counts(dev.seeds, after)},
        "agent_minutes_per_unit": minutes(ctx, recheck_tier),
        "verifier": verifier_counts(ctx, recheck_tier),
        "keep_recheck": gain["positive_recall"]["ci"] is not None
        and gain["positive_recall"]["ci"][0] > 0,
    }  # fmt: skip


def _binary_agreement(units: Sequence[ev.DevUnit], verdicts: Verdicts) -> dict:
    def stat(idx: list[int]) -> dict[str, float]:
        w = [units[i].weight for i in idx]
        hit = [(verdicts[units[i].unit_id] in POSITIVE_VERDICTS) == units[i].is_("positive")
               for i in idx]  # fmt: skip
        return {"agreement": sum(wi for wi, h in zip(w, hit, strict=True) if h) / sum(w)}

    return e5.with_ci(list(units), stat)["agreement"] if units else {}


# ---- C: the confirm arms -------------------------------------------------------------


def candidate_split(ctx: Context, tier: str) -> tuple[list[str], list[str], dict[str, str]]:
    """(candidates, sampled negatives, hypothesis verdict per unit) of a confirm tier."""
    entries = tier_entries(ctx.paths, ctx.pipeline, ctx.pipeline.tier(tier))
    cands = [e["unit_id"] for e in entries if not e["sampled_negative"]]
    negs = [e["unit_id"] for e in entries if e["sampled_negative"]]
    return cands, negs, {e["unit_id"]: e["hypothesis"]["verdict"] for e in entries}


def confirm_stats(units: Sequence[ev.DevUnit], verdicts: Verdicts) -> Callable:
    """Precision of confirmed positives and recall loss, over candidate units."""
    units = list(units)

    def stat(idx: list[int]) -> dict[str, float]:
        w = [units[i].weight for i in idx]
        y = [units[i].is_("positive") for i in idx]
        p = [verdicts[units[i].unit_id] in POSITIVE_VERDICTS for i in idx]
        rec = m.recall(p, y, w)
        return {"precision": m.precision(p, y, w), "recall_loss": 1 - rec}

    return stat


def _arm_on(ctx: Context, dev: Dev, arm: str, ids: set[str], cands: list[str],
            negs: list[str], hyp: dict[str, str]) -> dict:  # fmt: skip
    """One arm's metrics on the units in `ids` (all of which the arm labelled)."""
    by_id = {u.unit_id: u for u in dev.prob}
    v = {u: x for u, x in tier_verdicts(ctx, arm).items() if u in ids}
    cand_units = [by_id[u] for u in cands if u in ids and u in by_id]
    run_units = [by_id[u] for u in cands + negs if u in ids and u in by_id]
    neg_rows = [{"unit_id": u, "confirm": v[u], "xhigh": by_id[u].verdict}
                for u in negs if u in ids and u in by_id]  # fmt: skip
    return {
        "n_candidates_non_seed": len(cand_units),
        "n_sampled_negatives_non_seed": len(neg_rows),
        "candidates": e5.with_ci(cand_units, confirm_stats(cand_units, v)),
        "candidates_full": scored(cand_units, v),
        "run_set_vs_xhigh": scored(run_units, v),
        "vs_hypothesis": _hypothesis_agreement(run_units, v, hyp),
        "sampled_negatives": {
            "confirm_positive": sum(r["confirm"] in POSITIVE_VERDICTS for r in neg_rows),
            "of_which_xhigh_positive": sum(
                r["confirm"] in POSITIVE_VERDICTS and r["xhigh"] in POSITIVE_VERDICTS
                for r in neg_rows
            ),
        },  # fmt: skip
        "seeds": seed_counts([u for u in dev.seeds if u.unit_id in ids], v),
    }


def confirm_report(ctx: Context, dev: Dev, arms: list[str]) -> dict:
    """Exploratory: the confirm arms were stopped part-way by Claude usage limits, so each is
    scored on the units it finished, and both on the units both finished. The frozen arm
    rule is not applied. Disagreements with xhigh on the shared units are listed in the
    frozen reading order (sha256 of "e06-read:" + unit id)."""
    cands, negs, hyp = candidate_split(ctx, arms[0])
    done = {arm: set(tier_verdicts(ctx, arm)) for arm in arms}
    both = set.intersection(*done.values())
    by_id = {u.unit_id: u for u in dev.all}
    out: dict = {"exploratory": True, "n_entries": len(cands) + len(negs),
                 "n_candidates": len(cands), "n_sampled_negatives": len(negs),
                 "finished": {a: len(d) for a, d in done.items()}, "finished_by_both": len(both),
                 "own_set": {}, "shared_set": {}}  # fmt: skip
    for arm in arms:
        t = ctx.pipeline.tier(arm)
        out["own_set"][arm] = {"model": t.model, "effort": t.effort,
                               **_arm_on(ctx, dev, arm, done[arm], cands, negs, hyp),
                               "agent_minutes_per_unit": minutes(ctx, arm),
                               "verifier": verifier_counts(ctx, arm)}  # fmt: skip
        out["shared_set"][arm] = _arm_on(ctx, dev, arm, both, cands, negs, hyp)
    verdicts = {arm: tier_verdicts(ctx, arm) for arm in arms}
    rows = []
    for uid in hash_order("e06-read", sorted(both)):
        xhigh = by_id[uid].verdict
        row = {"unit_id": uid, "xhigh": xhigh, "hypothesis": hyp[uid],
               **{arm: verdicts[arm][uid] for arm in arms}}  # fmt: skip
        if any((row[a] in POSITIVE_VERDICTS) != (xhigh in POSITIVE_VERDICTS) for a in arms):
            rows.append(row)
    out["shared_disagreements_with_xhigh"] = rows
    if len(arms) == 2:
        shared = [u for u in dev.prob if u.unit_id in both and u.unit_id in cands]
        a, b = arms
        out["paired_difference_on_shared_candidates"] = {
            "arms": [a, b],
            **e5.paired(shared, confirm_stats(shared, verdicts[a]),
                        confirm_stats(shared, verdicts[b]), ["precision", "recall_loss"]),
        }  # fmt: skip
    return out


def _hypothesis_agreement(units: Sequence[ev.DevUnit], v: Verdicts, hyp: dict) -> dict:
    """Binary agreement and kappa of confirm with the OpenAI hypothesis (cross-family)."""
    units = list(units)

    def stat(idx: list[int]) -> dict[str, float]:
        w = [units[i].weight for i in idx]
        a = [str(v[units[i].unit_id] in POSITIVE_VERDICTS) for i in idx]
        b = [str(hyp[units[i].unit_id] in POSITIVE_VERDICTS) for i in idx]
        agree = sum(wi for wi, x, y in zip(w, a, b, strict=True) if x == y) / sum(w)
        return {"agreement": agree, "kappa": e5.weighted_kappa(a, b, w)}

    return e5.with_ci(units, stat)


# ---- D: the exclusion checks ---------------------------------------------------------


def exclusion_outcomes(ctx: Context, tier: str, demote: set[str]) -> dict[str, dict]:
    """Per checked unit: candidate kinds, each check's decision, and the final per-kind
    outcome, with the checks in `demote` turning a `reject` into `unresolved`."""
    t = ctx.pipeline.tier(tier)
    out = {}
    for entry in tier_entries(ctx.paths, ctx.pipeline, t):
        label = read_label(ctx.paths, t, entry["unit_id"])
        if label is None:
            out[entry["unit_id"]] = {
                "kinds": entry["kinds"],
                "checks": {},
                "fail_closed": True,
                "final": dict.fromkeys(entry["kinds"], "dropped:verifier"),
            }
            continue
        checks = {
            n: {**r, "decision": "unresolved" if n in demote and r["decision"] == "reject"
                else r["decision"]}
            for n, r in label["checks"].items()
        }  # fmt: skip
        out[entry["unit_id"]] = {
            "kinds": entry["kinds"],
            "checks": label["checks"],
            "fail_closed": False,
            "final": final_kinds(entry["kinds"], checks),
        }
    return out


def exclusion_report(ctx: Context, dev: Dev, tier: str) -> dict:
    by_id = {u.unit_id: u for u in dev.all}
    outcomes = exclusion_outcomes(ctx, tier, set())
    per_check: dict[str, dict] = {n: Counter() for n in CHECKS}
    weighted: dict[str, dict[str, float]] = {n: Counter() for n in CHECKS}
    for uid, o in outcomes.items():
        u = by_id[uid]
        w = u.weight or 0.0
        for name, r in o["checks"].items():
            per_check[name]["triggered"] += 1
            per_check[name][r["decision"]] += 1
            if r["decision"] != "reject":
                continue
            for kind in r["kinds"]:
                right = not u.is_(kind)  # xhigh does not have this kind: correct rejection
                tag = "correct_rejections" if right else "wrong_rejections"
                per_check[name][tag] += 1
                weighted[name][tag] += w
    demote = {n for n in CHECKS
              if weighted[n]["wrong_rejections"] > weighted[n]["correct_rejections"]}  # fmt: skip
    final = exclusion_outcomes(ctx, tier, demote)
    unit_rows = Counter()
    for uid, o in final.items():
        u = by_id[uid]
        survives = any(v == "instance" for v in o["final"].values())
        abstains = not survives and any(v.startswith("abstain") for v in o["final"].values())
        state = "instance" if survives else "abstention" if abstains else "rejected"
        unit_rows[f"{state}/xhigh_{'positive' if u.is_('positive') else 'negative'}"] += 1
    return {
        "n_units": len(outcomes),
        "fail_closed": sum(o["fail_closed"] for o in outcomes.values()),
        "per_check": {n: dict(c) for n, c in per_check.items()},
        "per_check_weighted": {n: dict(c) for n, c in weighted.items()},
        "demoted_to_abstention": sorted(demote),
        "units_after_rule": dict(unit_rows),
        "agent_minutes_per_unit": minutes(ctx, tier),
        "verifier": verifier_counts(ctx, tier),
    }  # fmt: skip


# ---- H: end to end --------------------------------------------------------------------


@dataclass(frozen=True)
class Stages:
    sol: Verdicts
    recheck: Verdicts
    exclusions: Verdicts  # exclusion decisions applied; unchecked candidates kept
    verifier: Verdicts  # and candidates whose exclusion file failed twice dropped (final)
    abstain_as_positive: Verdicts  # the final stage with abstentions counted positive


def pipeline_stages(
    ctx: Context, dev: Dev, tiers: dict[str, str], keep_recheck: bool, demote: set[str]
) -> Stages:
    """Each dev unit's verdict after each stage. Label files that failed verification twice
    are already `neither` at the Sol and re-check stages (fail closed)."""
    sol = complete(dev.all, tier_verdicts(ctx, tiers["sol"]))
    rc = after_recheck(sol, tier_verdicts(ctx, tiers["recheck"])) if keep_recheck else sol
    outcomes = exclusion_outcomes(ctx, tiers["exclusion"], demote)
    excl, final, loose = {}, {}, {}
    for u, v in rc.items():
        o = outcomes.get(u)
        if v not in POSITIVE_VERDICTS or o is None:
            excl[u] = final[u] = loose[u] = v
            continue
        states = o["final"]
        final[u] = verdict_of({k for k, st in states.items() if st == "instance"})
        excl[u] = v if o["fail_closed"] else final[u]
        loose[u] = verdict_of({k for k, st in states.items() if st == "instance"
                               or st.startswith("abstain")})  # fmt: skip
    return Stages(sol, rc, excl, final, loose)


def end_to_end_report(
    ctx: Context, dev: Dev, tiers: dict[str, str], keep_recheck: bool, demote: set[str]
) -> dict:
    s = pipeline_stages(ctx, dev, tiers, keep_recheck, demote)
    stages = {"sol": s.sol, "plus_recheck": s.recheck, "plus_exclusions": s.exclusions,
              "plus_verifier": s.verifier,
              "abstentions_counted_positive": s.abstain_as_positive}  # fmt: skip
    return {
        "tiers": tiers,
        "keep_recheck": keep_recheck,
        "demoted_checks": sorted(demote),
        "stages": {name: scored(dev.prob, v) for name, v in stages.items()},
        "seeds": {name: seed_counts(dev.seeds, v) for name, v in stages.items()},
        "final_positive_units": sum(v in POSITIVE_VERDICTS for v in s.verifier.values()),
        "final_minus_recheck": e5.paired(
            dev.prob,
            stat_fn(dev.prob, s.verifier),
            stat_fn(dev.prob, s.recheck),
            [f"{t}_{x}" for t in e5.TARGETS for x in ("recall", "precision", "kappa")],
        ),
    }


# ---- I: scale wave and projection --------------------------------------------------------


def scale_report(ctx: Context, tier: str, reference: str) -> dict:
    runs = dispatch.read_runs(ctx.paths.exp / "runs" / f"{tier}.jsonl")
    t = ctx.pipeline.tier(tier)
    mins = [x for r in runs.values() if (x := dispatch.run_minutes(ctx.paths, t, r)) is not None]
    starts = sorted(r.started_at for r in runs.values())
    by_id = tier_verdicts(ctx, tier)
    ref = tier_verdicts(ctx, reference)
    common = sorted(by_id.keys() & ref.keys())
    same = sum((by_id[u] in POSITIVE_VERDICTS) == (ref[u] in POSITIVE_VERDICTS) for u in common)
    return {
        "runs": len(runs),
        "start_spread_s": (starts[-1] - starts[0]).total_seconds() if starts else None,
        "outcomes": dict(Counter(r.end["outcome"] for r in runs.values() if r.end)),
        "run_minutes": {"median": statistics.median(mins), "min": min(mins), "max": max(mins)}
        if mins else None,
        "agent_minutes_per_unit": minutes(ctx, tier),
        "e05_agent_minutes_per_unit": E05_MINUTES_PER_UNIT,
        "binary_agreement_with_e05_sol": {"n": len(common),
                                          "agree": same / len(common) if common else math.nan},
    }  # fmt: skip


def projection(rates: dict[str, float], minutes_per_unit: dict[str, float]) -> dict:
    """Agent-hours and wall clock per E07 tier: units = new census units x referral rate."""
    out = {}
    for tier, rate in rates.items():
        units = NEW_CENSUS_UNITS * rate
        hours = units * minutes_per_unit[tier] / 60
        out[tier] = {"referral_rate": rate, "units": units,
                     "agent_minutes_per_unit": minutes_per_unit[tier], "agent_hours": hours,
                     **{f"wall_hours_at_{p}": hours / p for p in PARALLEL}}  # fmt: skip
    controls = 2 * CONTROL_SAMPLE * minutes_per_unit["sol"] / 60
    out["sol_controls"] = {"units": 2 * CONTROL_SAMPLE, "agent_hours": controls,
                           **{f"wall_hours_at_{p}": controls / p for p in PARALLEL}}  # fmt: skip
    for p in PARALLEL:
        out[f"total_wall_hours_at_{p}"] = sum(
            v[f"wall_hours_at_{p}"] for v in out.values() if isinstance(v, dict)
        )
    return out


def referral_rates(dev: Dev, stages: Stages, recheck_ids: set[str]) -> dict[str, float]:
    """Weighted share of dev units reaching each tier."""
    w = {u.unit_id: u.weight for u in dev.prob}
    total = sum(w.values())

    def share(ids: set[str]) -> float:
        return sum(w[u] for u in ids if u in w) / total

    cands = {u for u, v in stages.recheck.items() if v in POSITIVE_VERDICTS}
    return {"sol": 1.0, "recheck": share(recheck_ids), "exclusion": share(cands)}


# ---- driver ------------------------------------------------------------------------------

PARTS = ("recheck", "confirm", "exclusion", "e2e", "scale", "controls-smoke", "projection")


def _results(ctx: Context, part: str) -> dict:
    return json.loads((ctx.paths.exp / "results" / f"{part}.json").read_text())


def frozen_choices(ctx: Context, stages: dict) -> tuple[bool, set[str]]:
    """The B and D decisions, read from their results files."""
    keep = _results(ctx, "recheck")["keep_recheck"]
    demote = set(_results(ctx, "exclusion")["demoted_to_abstention"])
    return keep, demote | set(stages.get("demoted_checks", []))


def _pipeline_tiers(stages: dict) -> dict[str, str]:
    return {"sol": stages["label"], "recheck": stages["recheck"],
            "exclusion": stages["exclusion"]}  # fmt: skip


def run_part(ctx: Context, part: str, stages: dict) -> dict:
    """Compute one part's report and write `<exp>/results/<part>.json`."""
    dev = load(ctx)
    if part == "recheck":
        report = recheck_report(ctx, dev, stages["label"], stages["recheck"])
    elif part == "confirm":
        report = confirm_report(ctx, dev, stages["confirm_arms"])
    elif part == "exclusion":
        report = exclusion_report(ctx, dev, stages["exclusion"])
    elif part == "e2e":
        keep, demote = frozen_choices(ctx, stages)
        tiers = _pipeline_tiers(stages)
        report = end_to_end_report(ctx, dev, tiers, keep, demote)
    elif part == "scale":
        report = scale_report(ctx, stages["scale"], stages["label"])
    elif part == "controls-smoke":
        verdicts = complete(dev.all, tier_verdicts(ctx, stages["label"]))
        con = connection(ctx.paths)
        report = {
            "note": "smoke test on the 250 dev units with the E05 Sol labels; not a result",
            "same_goal_pairs": controls.same_goal_pairs(verdicts, ctx.units),
            "no_claim": controls.no_claim(con, verdicts, ctx.units),
            "scaffold_discontinuity": controls.scaffold_discontinuity(con, verdicts, ctx.units),
        }
    elif part == "projection":
        keep, demote = frozen_choices(ctx, stages)
        tiers = _pipeline_tiers(stages)
        s = pipeline_stages(ctx, dev, tiers, keep, demote)
        recheck_ids = set(tier_verdicts(ctx, stages["recheck"])) if keep else set()
        rates = referral_rates(dev, s, recheck_ids)
        per_unit = {"sol": E05_MINUTES_PER_UNIT, "recheck": minutes(ctx, stages["recheck"]),
                    "exclusion": minutes(ctx, stages["exclusion"])}  # fmt: skip
        if not keep:
            rates.pop("recheck")
        report = projection(rates, {k: v for k, v in per_unit.items() if v is not None})
    else:
        raise SystemExit(f"part must be one of {PARTS}")
    report = {"part": part, "stages": stages, **provenance(ctx.paths), **report}
    write_json(ctx.paths.exp / "results" / f"{part}.json", report)
    return report
