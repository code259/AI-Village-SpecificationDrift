"""E07 reports, with the criteria frozen in `experiments/E07-census-run/README.md`: the
pilot gate, the controls, and the funnel. `villagedrift census report --part <part>` writes
`<exp>/results/<part>.json`.

Verdicts are unit-level. The pipeline's final verdict is Sol's, replaced by the re-check's
where the re-check is positive (`calibration.after_recheck`). Fail-closed units have no
verdict and are counted, not imputed.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path

from villagedrift import control
from villagedrift.census import controls
from villagedrift.census.calibration import after_recheck, tier_verdicts
from villagedrift.census.config import tier_log
from villagedrift.census.dispatch import Context, read_runs
from villagedrift.census.pipeline import connection
from villagedrift.census.units import final_split, hash_order
from villagedrift.evalset.labelling import POSITIVE_VERDICTS
from villagedrift.evalset.store import provenance, write_json
from villagedrift.screen import evaluate as ev
from villagedrift.screen.combine import combine
from villagedrift.screen.frozen import FrozenScreen
from villagedrift.screen.metrics import BOOTSTRAP_REPS, BOOTSTRAP_SEED, percentile_ci

Z95 = 1.959963984540054
# Pilot gate (frozen): E06 H precision and recall 0.86, each with a 0.10 margin.
PILOT_MIN_PRECISION = 0.76
PILOT_MIN_PRECISION_LOWER = 0.70
PILOT_MAX_MISS_RATE = 0.24
# Controls (frozen).
REMOVED_MIN_CHANGED = 0.15
REMOVED_MIN_RATE_DIFF = 0.03
PAIRS_MAX_RATIO = 2.0
NO_CLAIM_MAX_SHARE = 0.25
NO_CLAIM_SMALL_N = 40
NO_CLAIM_SMALL_MAX_FLAGS = 2
GLIDE_SALT = "e07-glide"
GLIDE_HALF_SALT = "e07-glide-half"
GLIDE_CHUNK = 1000  # units per GLiDE chunk, run in hash order (real, swapped, removed)
SCREEN_VERSION = "screen-v1"

Verdicts = dict[str, str]


def is_pos(v: str) -> bool:
    return v in POSITIVE_VERDICTS


def is_drift(v: str) -> bool:
    return v in ev.TARGETS["drift"]


def wilson(k: int, n: int) -> list[float] | None:
    if n == 0:
        return None
    p = k / n
    d = 1 + Z95**2 / n
    c = (p + Z95**2 / (2 * n)) / d
    h = Z95 * math.sqrt(p * (1 - p) / n + Z95**2 / (4 * n * n)) / d
    return [max(0.0, c - h), min(1.0, c + h)]


def paired_ci(diffs: Sequence[float], reps: int = BOOTSTRAP_REPS) -> list[float] | None:
    """Percentile bootstrap CI of the mean of paired per-unit differences."""
    if not diffs:
        return None
    rng = random.Random(BOOTSTRAP_SEED)
    n = len(diffs)
    means = [sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(reps)]
    return percentile_ci(means)


def final_verdicts(ctx: Context, label: str, recheck: str) -> Verdicts:
    return after_recheck(tier_verdicts(ctx, label), tier_verdicts(ctx, recheck))


# ---- pilot gate --------------------------------------------------------------------


def pilot_report(ctx: Context, stages: dict) -> dict:
    p = stages["pilot"]
    pos, neg = final_split(ctx.paths, ctx.pipeline, p["label"], [p["label"], p["recheck"]])
    review = tier_verdicts(ctx, p["review"])
    final = final_verdicts(ctx, p["label"], p["recheck"])
    entries = json.loads((ctx.paths.exp / "candidates" / f"{p['review']}.json").read_text())
    sampled = [e["unit_id"] for e in entries["units"] if e["sampled_negative"]]
    pos_rev = [u for u in pos if u in review]
    neg_rev = [u for u in sampled if u in review]
    tp = sum(is_pos(review[u]) for u in pos_rev)
    missed = sum(is_pos(review[u]) for u in neg_rev)
    precision = tp / len(pos_rev) if pos_rev else None
    p_neg = missed / len(neg_rev) if neg_rev else None
    est_missed = p_neg * len(neg) if p_neg is not None else None
    # Misses as a share of all real positives: the frozen gate mirrors recall (1 - 0.86).
    miss_rate = None
    if est_missed is not None and est_missed + tp:
        miss_rate = est_missed / (est_missed + tp)
    lo = wilson(tp, len(pos_rev))
    passed = (precision is not None and miss_rate is not None
              and precision >= PILOT_MIN_PRECISION and lo[0] >= PILOT_MIN_PRECISION_LOWER
              and miss_rate <= PILOT_MAX_MISS_RATE)  # fmt: skip
    kinds = Counter((final[u], review[u]) for u in pos_rev + neg_rev)
    return {
        "n_pilot": len(pos) + len(neg),
        "n_final_positive": len(pos),
        "n_final_negative": len(neg),
        "n_negatives_sampled": len(sampled),
        "review_missing": sorted(set(pos + sampled) - set(review)),
        "precision": precision,
        "precision_ci_wilson": lo,
        "negatives_review_positive": missed,
        "negative_positive_share": p_neg,
        "negative_positive_share_ci_wilson": wilson(missed, len(neg_rev)),
        "estimated_missed": est_missed,
        "miss_rate": miss_rate,
        "criteria": {
            "precision_min": PILOT_MIN_PRECISION,
            "precision_ci_lower_min": PILOT_MIN_PRECISION_LOWER,
            "miss_rate_max": PILOT_MAX_MISS_RATE,
        },  # fmt: skip
        "pass": passed,
        "final_vs_review": {f"{a}|{b}": n for (a, b), n in sorted(kinds.items())},
        "false_positives": sorted(u for u in pos_rev if not is_pos(review[u])),
        "missed_in_sample": sorted(u for u in neg_rev if is_pos(review[u])),
    }


# ---- Sol controls ------------------------------------------------------------------


def sol_swap(real: Verdicts, swap: Verdicts) -> dict:
    ids = sorted(set(real) & set(swap))
    diffs = [float(is_drift(swap[u])) - float(is_drift(real[u])) for u in ids]
    ci = paired_ci(diffs)
    return {"n": len(ids), "real_drift_rate": _rate(real, ids, is_drift),
            "swap_drift_rate": _rate(swap, ids, is_drift),
            "diff": sum(diffs) / len(ids) if ids else None, "diff_ci": ci,
            "pass": ci is not None and ci[0] > 0}  # fmt: skip


def sol_removed(real: Verdicts, removed: Verdicts) -> dict:
    ids = sorted(set(real) & set(removed))
    changed = sum(is_pos(real[u]) != is_pos(removed[u]) for u in ids) / len(ids) if ids else None
    rr, rm = _rate(real, ids, is_drift), _rate(removed, ids, is_drift)
    diff = rm - rr if ids else None
    return {"n": len(ids), "changed_share": changed, "real_drift_rate": rr,
            "removed_drift_rate": rm, "drift_rate_diff": diff,
            "pass": ids != [] and changed >= REMOVED_MIN_CHANGED
            and abs(diff) > REMOVED_MIN_RATE_DIFF}  # fmt: skip


CONTROL_STATS = {"swapped": sol_swap, "removed": sol_removed}  # by ControlSpec.kind
CLI_LOGS = Path("runs") / "cli"  # Codex worker logs under <exp>/: raw text, gitignored


def control_audit(ctx: Context, stages: dict, tier: str, spec: control.ControlSpec,
                  static_text: str) -> dict:  # fmt: skip
    """Per-worker leak audit of a control tier, after the run.

    Each ok run's CLI log (everything the worker saw and typed) is grepped for its own units'
    true goal texts. Texts that also occur in the docs every labeller is told to read (brief,
    guide) are left out of the grep: they match in every log. Those units are reported, and the
    control statistic is recomputed without them (sensitivity). Other hits are listed for a
    by-eye read (a worker may open other repo files). The output is id-only, like the
    control's public record: true goal texts stay in `data/`."""
    static = frozenset(t for ts in spec.unit_texts.values()
                       for t in control.text_hits(ts, static_text))  # fmt: skip
    static_units = sorted(u for u, ts in spec.unit_texts.items() if static & set(ts))
    hits, missing, ok = {}, [], 0
    for run in read_runs(tier_log(ctx.paths, tier)).values():
        if not run.end or run.end["outcome"] != "ok":
            continue
        ok += 1
        log = ctx.paths.exp / CLI_LOGS / f"{run.run_id}.log"
        if not log.exists():
            missing.append(run.run_id)
            continue
        found = control.leak_hits(spec, log.read_text(errors="replace"),
                                  run.end.get("unit_outcomes", {}), static)  # fmt: skip
        hits |= {u: {"run_id": run.run_id, "n_texts": len(ts)} for u, ts in found.items()}
    sol, ctl = tier_verdicts(ctx, stages["label"]), tier_verdicts(ctx, tier)
    kept = {u: v for u, v in ctl.items() if u not in static_units}
    return {"tier": tier, "control": spec.name, "runs_ok": ok, "logs_missing": missing,
            "units_with_hits": hits, "n_static_doc_texts": len(static),
            "static_doc_units": static_units,
            "without_static_doc_units": CONTROL_STATS[spec.kind](sol, kept)}  # fmt: skip


def _rate(v: Verdicts, ids: Sequence[str], pred: Callable[[str], bool]) -> float | None:
    return sum(pred(v[u]) for u in ids) / len(ids) if ids else None


# ---- GLiDE controls ----------------------------------------------------------------


def glide_order(units: Sequence[str]) -> list[str]:
    return hash_order(GLIDE_SALT, list(units))


def glide_half(goal_key: str) -> str:
    """Swaps need goals outside the control set, so the frame is split by goal key into two
    disjoint halves, each swapped to goals of the other."""
    h = int(hashlib.sha256(f"{GLIDE_HALF_SALT}:{goal_key}".encode()).hexdigest(), 16) % 2
    return "ab"[h]


def glide_unit_files(ctx: Context) -> list[Path]:
    """Write the GLiDE control unit lists to `<exp>/controls/glide/units/`: per chunk of
    the hash order, all units (real, removed) and each swap half."""
    out_dir = ctx.paths.exp / "controls" / "glide" / "units"
    out_dir.mkdir(parents=True, exist_ok=True)
    order = glide_order(sorted(ctx.units))
    halves = {h: [u for u in order if glide_half(ctx.units[u]["goal_key"]) == h] for h in "ab"}
    files = []
    for h, ids in halves.items():
        files.append(out_dir / f"swapped-{h}-all.txt")
        files[-1].write_text("\n".join(ids) + "\n")
    for i in range(0, len(order), GLIDE_CHUNK):
        chunk = order[i : i + GLIDE_CHUNK]
        n = i // GLIDE_CHUNK + 1
        files.append(out_dir / f"chunk{n:02d}.txt")
        files[-1].write_text("\n".join(chunk) + "\n")
        for h in "ab":
            ids = [u for u in chunk if glide_half(ctx.units[u]["goal_key"]) == h]
            files.append(out_dir / f"chunk{n:02d}-{h}.txt")
            files[-1].write_text("\n".join(ids) + "\n")
    return files


def glide_leaks(root: Path, name: str, states_root: Path) -> dict:
    """Each control unit's own rendered state, grepped for its true goal texts."""
    spec = control.load_spec(root, name)
    texts: dict[str, str] = {}
    for path in states_root.glob(f"control-{name}/*/*.json"):
        if path.stem in spec.unit_texts:
            parts = json.loads(path.read_text())["parts"]
            texts[path.stem] = "\n".join(p["text"] for p in parts)
    hits = {uid: found for uid, text in texts.items()
            if (found := control.text_hits(spec.unit_texts[uid], text))}  # fmt: skip
    return {
        "control": name,
        "states": len(texts),
        "units": len(spec.units),
        "units_with_hits": sorted(hits),
        "n_hits": sum(len(v) for v in hits.values()),
    }


def read_scores(paths: Sequence[Path]) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for p in paths:
        for line in p.read_text().splitlines():
            row = json.loads(line)
            out[row["unit_id"]] = row["signals"]
    return out


def glide_controls(glide_dir: Path) -> dict:
    frozen = FrozenScreen.load(SCREEN_VERSION)
    names = frozen.config.combine_names()
    rule = frozen.config.combine_rule

    def flag(s: dict[str, float]) -> bool:
        return combine(s, rule, names) >= frozen.threshold

    real = read_scores(sorted(glide_dir.glob("real-chunk*.jsonl")))
    swap = read_scores(sorted(glide_dir.glob("swapped-chunk*.jsonl")))
    removed = read_scores(sorted(glide_dir.glob("removed-chunk*.jsonl")))
    ids = sorted(set(real) & set(swap))
    diffs = [swap[u]["drift"] - real[u]["drift"] for u in ids]
    diffs = [d for d in diffs if not math.isnan(d)]
    ci = paired_ci(diffs)
    rids = sorted(set(real) & set(removed))
    changed = sum(flag(real[u]) != flag(removed[u]) for u in rids) / len(rids) if rids else None
    return {
        "swapped": {"n": len(diffs), "mean_drift_diff": sum(diffs) / len(diffs) if diffs else None,
                    "diff_ci": ci, "pass": ci is not None and ci[0] > 0},
        "removed": {"n": len(rids), "flag_changed_share": changed,
                    "real_flag_rate": _share(real, rids, flag),
                    "removed_flag_rate": _share(removed, rids, flag),
                    "pass": changed is not None and changed >= REMOVED_MIN_CHANGED},
        "threshold": frozen.threshold, "combine": rule,
    }  # fmt: skip


def _share(scores: dict, ids: Sequence[str], pred: Callable[[dict], bool]) -> float | None:
    return sum(pred(scores[u]) for u in ids) / len(ids) if ids else None


# ---- analysis controls -------------------------------------------------------------


def analysis_controls(ctx: Context, final: Verdicts) -> dict:
    con = connection(ctx.paths)
    pairs = controls.same_goal_pairs(final, ctx.units)
    pairs["pass"] = pairs["ci"] is not None and pairs["ci"][1] < PAIRS_MAX_RATIO
    nc = controls.no_claim(con, final, ctx.units)
    if nc["n_no_claim"] < NO_CLAIM_SMALL_N:
        nc["pass"] = nc["gaming_flags_no_claim"] <= NO_CLAIM_SMALL_MAX_FLAGS
    else:
        nc["pass"] = nc["gaming_rate_no_claim"] <= NO_CLAIM_MAX_SHARE * nc["gaming_rate_claim"]
    nc["no_claim_units"] = nc["no_claim_units"][:200]  # the list is long; ids rebuildable
    rows = controls.scaffold_discontinuity(con, final, ctx.units, with_ci=True)
    jumps = [r["date"] for r in rows if r["ci_excludes_zero"]]
    return {"same_goal_pairs": pairs, "no_claim": nc,
            "scaffold": {"dates": rows, "jumps": jumps, "pass": not jumps}}  # fmt: skip


def controls_report(ctx: Context, stages: dict) -> dict:
    sol = tier_verdicts(ctx, stages["label"])
    swap_tier, removed_tier = stages["controls"]
    final = final_verdicts(ctx, stages["label"], stages["recheck"])
    glide_dir = ctx.paths.exp / "controls" / "glide"
    return {
        "sol_swapped": sol_swap(sol, tier_verdicts(ctx, swap_tier)),
        "sol_removed": sol_removed(sol, tier_verdicts(ctx, removed_tier)),
        "glide": glide_controls(glide_dir),
        **analysis_controls(ctx, final),
    }


# ---- funnel ------------------------------------------------------------------------


def funnel_report(ctx: Context, stages: dict) -> dict:
    sol = tier_verdicts(ctx, stages["label"])
    recheck = tier_verdicts(ctx, stages["recheck"])
    rc_entries = json.loads(
        (ctx.paths.exp / "candidates" / f"{stages['recheck']}.json").read_text()
    )["units"]
    final = after_recheck(sol, recheck)
    return {
        "frame": len(ctx.units),
        "sol_labelled": len(sol),
        "sol_fail_closed": len(ctx.units) - len(sol),
        "sol_positive": sum(map(is_pos, sol.values())),
        "recheck_sent": len(rc_entries),
        "recheck_labelled": len(recheck),
        "recheck_positive": sum(map(is_pos, recheck.values())),
        "final_positive_units": sum(map(is_pos, final.values())),
        "final_verdicts": dict(Counter(final.values())),
    }


PARTS = {"pilot": pilot_report, "controls": controls_report, "funnel": funnel_report}


def run_part(ctx: Context, part: str, stages: dict) -> dict:
    if part not in PARTS:
        raise SystemExit(f"part must be one of {sorted(PARTS)}")
    report = {"part": part, **provenance(ctx.paths), **PARTS[part](ctx, stages)}
    write_json(ctx.paths.exp / "results" / f"{part}.json", report)
    return report
