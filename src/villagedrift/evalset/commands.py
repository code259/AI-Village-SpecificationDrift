"""`villagedrift eval ...`: one command per code step of the eval set (E02)."""

from __future__ import annotations

import argparse
import logging
from collections import Counter
from pathlib import Path

from villagedrift.db import connect, register_views
from villagedrift.evalset.labelling import (
    context,
    finalize,
    make_batches,
    verify_pass,
    write_jsonl,
)
from villagedrift.evalset.sampling import (
    DRAWS,
    draw_sample,
    frame_probabilities,
    inclusion_probability,
)
from villagedrift.evalset.signals import Signals, compute_signals
from villagedrift.evalset.store import (
    UNIT_COLUMNS,
    Paths,
    fmt_num,
    load_design,
    read_units,
    unit_row,
    write_csv,
    write_run,
)
from villagedrift.evalset.units import Unit, load_frame
from villagedrift.evalset.verify import verify_file

log = logging.getLogger("villagedrift.eval")

FRAME_COLUMNS = (
    "unit_id", "agent_id", "day", "regime", "goal_key", "n_sessions", "excluded", "p_random",
    "p_signal", "p_goal_cov", "p_agent_cov", "pi", "signal_score", "signals_fired", "overlap",
    "overlap_drop", "counter_growth", "keywords",
)  # fmt: skip


def sample(paths: Paths) -> None:
    """Draw the units: labels/eval_units.csv (sample), labels/frame.csv (every unit's pi)."""
    design = load_design(paths.sample_config)
    con = _connect(paths)
    units = load_frame(con)
    log.info("frame: %d agent-days; computing signals", len(units))
    signals = compute_signals(con, units)
    p = frame_probabilities(units, signals, design)
    sampled = draw_sample(units, signals, design)
    write_csv(paths.units_csv, [unit_row(s) for s in sampled], UNIT_COLUMNS)

    frame_rows = [frame_row(u, signals[u.unit_id], p.get(u.unit_id)) for u in units]
    write_csv(paths.frame_csv, frame_rows, FRAME_COLUMNS)

    pis = [s.pi for s in sampled if s.pi is not None]
    summary = {
        "frame_units": len(units),
        "excluded_units": sorted(design.excluded),
        "sampled": len(sampled),
        "by_stratum": dict(Counter(s.stratum for s in sampled)),
        "by_draw": dict(Counter(d for s in sampled for d in s.draws)),
        "by_regime": dict(sorted(Counter(s.unit.regime for s in sampled).items())),
        "by_provider": dict(Counter(s.unit.provider for s in sampled).most_common()),
        "agents_covered": len({s.unit.agent_id for s in sampled}),
        "agents_in_frame": len({u.agent_id for u in units}),
        "goals_covered": len({s.unit.goal_key for s in sampled}),
        "goals_in_frame": len({u.goal_key for u in units}),
        "expected_probability_sample_size": round(
            sum(inclusion_probability(d) for d in p.values()), 1
        ),
        "pi_min": min(pis),
        "pi_max": max(pis),
    }
    out = write_run(paths, "sample", {"design_file": str(paths.sample_config.name), **summary})
    log.info("sampled %d units (%s); run record %s", len(sampled), summary["by_stratum"], out)


def frame_row(u: Unit, sig: Signals, pu: dict[str, float] | None) -> dict:
    return {
        "unit_id": u.unit_id,
        "agent_id": u.agent_id,
        "day": u.day.isoformat(),
        "regime": u.regime,
        "goal_key": u.goal_key,
        "n_sessions": u.n_sessions,
        "excluded": pu is None,
        **{f"p_{d}": fmt_num(pu[d]) if pu else "" for d in DRAWS},
        "pi": fmt_num(inclusion_probability(pu)) if pu else "",
        "signal_score": sig.score,
        "signals_fired": "|".join(sig.fired),
        "overlap": fmt_num(sig.overlap),
        "overlap_drop": fmt_num(sig.overlap_drop),
        "counter_growth": fmt_num(sig.counter_growth),
        "keywords": sig.keywords,
    }


def _connect(paths: Paths):
    con = connect(paths.derived)
    register_views(con, paths.derived)
    return con


def check(paths: Paths, file: Path, brief: str) -> None:
    """Verify one label file (the labelling subagents run this on their own output)."""
    units = read_units(paths)
    uid = file.stem
    if uid not in units:
        raise SystemExit(f"FAIL {uid}: not an eval unit (file name must be <unit_id>.json)")
    result = verify_file(_connect(paths), file, context(units[uid]), brief, paths.schema)
    if result.ok:
        print(f"OK {uid}")
        return
    print(f"FAIL {uid}")
    for e in result.errors:
        print(f"  - {e}")
    raise SystemExit(1)


def batches(paths: Paths, brief: str, pass_name: str, size: int, round_name: str,
            units_file: Path | None) -> None:  # fmt: skip
    subset = units_file.read_text().split() if units_file else None
    written = make_batches(paths, brief, pass_name, size, round_name, subset)
    for path in written:
        print(path.relative_to(paths.root))
    log.info("%d batches written", len(written))


def verify(paths: Paths, brief: str, pass_name: str, quarantine: bool) -> None:
    results = verify_pass(_connect(paths), paths, brief, pass_name, quarantine)
    failed = [r for r in results if not r.ok]
    write_run(paths, f"verify-{brief}-{pass_name}", {
        "labels": len(results), "passed": len(results) - len(failed), "failed": len(failed),
        "failed_units": [r.unit_id for r in failed], "quarantined": quarantine,
    })  # fmt: skip
    for r in failed:
        print(
            f"FAIL {r.unit_id}: {r.errors[0]}"
            + (f" (+{len(r.errors) - 1})" if len(r.errors) > 1 else "")
        )
    print(f"{len(results) - len(failed)}/{len(results)} labels pass")


def finalize_labels(paths: Paths, brief: str, pass_name: str) -> None:
    rows = finalize(_connect(paths), paths, brief, pass_name)
    write_jsonl(paths.final_labels, rows)
    write_run(paths, "finalize", {
        "brief": brief, "pass": pass_name, "units": len(rows),
        "verdicts": dict(Counter(r["verdict"] for r in rows)),
        "fail_closed": sum(r["status"] == "fail_closed" for r in rows),
    })  # fmt: skip
    log.info("wrote %d final labels to %s", len(rows), paths.final_labels)


def add_parser(sub: argparse._SubParsersAction) -> None:
    ev = sub.add_parser("eval", help="eval-set steps (experiments/E02-eval-set)")
    ev.add_argument("--root", type=Path, default=Path.cwd(), help="repo root (default: cwd)")
    steps = ev.add_subparsers(dest="step", required=True)
    steps.add_parser("sample", help="draw the eval units")
    chk = steps.add_parser("check", help="verify one label file (schema, consistency, quotes)")
    chk.add_argument("file", type=Path)
    chk.add_argument("--brief", required=True)
    bat = steps.add_parser("batches", help="write batch files of units still to label")
    bat.add_argument("--brief", required=True)
    bat.add_argument("--pass", dest="pass_name", required=True)
    bat.add_argument("--size", type=int, required=True)
    bat.add_argument("--round", dest="round_name", required=True)
    bat.add_argument("--units", type=Path, help="file of unit ids to restrict to")
    ver = steps.add_parser("verify", help="verify every label of a pass")
    ver.add_argument("--brief", required=True)
    ver.add_argument("--pass", dest="pass_name", required=True)
    ver.add_argument("--quarantine", action="store_true", help="move failing files to failed/")
    fin = steps.add_parser("finalize", help="write labels/eval_labels.jsonl (fail-closed)")
    fin.add_argument("--brief", required=True)
    fin.add_argument("--pass", dest="pass_name", required=True)


def run(args: argparse.Namespace) -> None:
    paths = Paths(args.root)
    if args.step == "sample":
        sample(paths)
    elif args.step == "check":
        check(paths, args.file, args.brief)
    elif args.step == "batches":
        batches(paths, args.brief, args.pass_name, args.size, args.round_name, args.units)
    elif args.step == "verify":
        verify(paths, args.brief, args.pass_name, args.quarantine)
    elif args.step == "finalize":
        finalize_labels(paths, args.brief, args.pass_name)
