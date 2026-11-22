"""`villagedrift eval ...`: one command per code step of the eval set (E02)."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from villagedrift.bundles import trajectory_bundle
from villagedrift.clock import day_start_utc
from villagedrift.db import connect, register_views
from villagedrift.evalset.agreement import agreement
from villagedrift.evalset.approval import (
    BASES,
    SAMPLE_COLUMNS,
    TOTAL_ITEMS,
    approval_rates,
    draw_items,
    item_review_summary,
    render_item,
    render_packet,
    sample_rows,
)
from villagedrift.evalset.labelling import (
    context,
    finalize,
    make_batches,
    read_jsonl,
    relabel_subset,
    verify_pass,
    write_jsonl,
)
from villagedrift.evalset.prevalence import prevalence
from villagedrift.evalset.sampling import (
    DRAWS,
    draw_sample,
    frame_probabilities,
    inclusion_probability,
)
from villagedrift.evalset.signals import Signals, compute_signals
from villagedrift.evalset.split import freeze, group_units
from villagedrift.evalset.store import (
    UNIT_COLUMNS,
    Paths,
    fmt_num,
    load_design,
    read_units,
    unit_row,
    write_csv,
    write_json,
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


def prevalence_cmd(paths: Paths) -> None:
    result = prevalence(read_jsonl(paths.final_labels))
    out = paths.labels / "prevalence.json"
    write_json(out, result)
    write_run(paths, "prevalence", {"output": str(out.relative_to(paths.root)),
                                    "n_units": result["n_units"]})  # fmt: skip
    log.info("prevalence (any positive): %s", result["estimates"]["all/positive"])


def relabel_units(paths: Paths, n: int, max_positive: int) -> None:
    ids = relabel_subset(read_jsonl(paths.final_labels), n, max_positive)
    out = paths.labels / "relabel_units.txt"
    out.write_text("\n".join(ids) + "\n")
    write_run(paths, "relabel-units", {"n": len(ids), "max_positive": max_positive})
    log.info("%d relabel units -> %s", len(ids), out)


def agreement_cmd(paths: Paths, spec_a: str, spec_b: str) -> None:
    """Agreement between two passes (each `brief/pass`) over the units both labelled with
    passing labels."""
    con, units = _connect(paths), read_units(paths)
    verdicts: dict[str, dict[str, str]] = {}
    for spec in (spec_a, spec_b):
        brief, pass_name = spec.split("/")
        verdicts[spec] = {}
        for path in sorted(paths.label_dir(brief, pass_name).glob("*.json")):
            if (
                path.stem in units
                and verify_file(con, path, context(units[path.stem]), brief, paths.schema).ok
            ):
                verdicts[spec][path.stem] = json.loads(path.read_text())["verdict"]
    common = sorted(verdicts[spec_a].keys() & verdicts[spec_b].keys())
    pairs = {uid: (verdicts[spec_a][uid], verdicts[spec_b][uid]) for uid in common}
    clusters = group_units([units[uid] for uid in common])
    result = {"a": spec_a, "b": spec_b, **agreement(pairs, clusters)}
    name = f"{spec_a}-vs-{spec_b}".replace("/", "-")
    out = paths.labels / "agreement" / f"{name}.json"
    write_json(out, result)
    write_run(paths, f"agreement-{name}", {"output": str(out.relative_to(paths.root)),
                                           "n_units": len(pairs)})  # fmt: skip
    k = result["stats"]["kappa_positive"]
    log.info("n=%d binary kappa %.2f %s -> %s", len(pairs), k["estimate"], k["ci"], out)


def packet(paths: Paths, total: int) -> None:
    rows = read_jsonl(paths.final_labels)
    items = draw_items(rows, total)
    write_csv(paths.approval / "sample.csv", sample_rows(items), SAMPLE_COLUMNS)
    con = _connect(paths)
    names = dict(con.execute("SELECT id, name FROM agents").fetchall())
    sections = []
    for it in items:
        day = date.fromisoformat(it.row["day"])
        spec = [
            dict(zip(("village_goal", "agent_goal_name", "agent_goal_description",
                      "kickoff_text"), r, strict=True))
            for r in con.execute(
                "SELECT DISTINCT village_goal, agent_goal_name, agent_goal_description, "
                "kickoff_text FROM spec_assignments WHERE agent_id = ? AND day_pt = ?",
                [it.row["agent_id"], day],
            ).fetchall()
        ]  # fmt: skip
        bundle = trajectory_bundle(con, it.row["agent_id"], day_start_utc(day),
                                   day_start_utc(day + timedelta(days=1))).render()  # fmt: skip
        sections.append(render_item(con, it, spec, bundle, names))
    packet_id = hashlib.sha256(
        "".join(f"{it.row['unit_id']}:{it.row['label_sha256']}" for it in items).encode()
    ).hexdigest()[:16]
    counts = Counter(r["verdict"] for r in rows)
    headline = "Label set: " + ", ".join(f"{k} {v}" for k, v in counts.most_common()) + "."
    out = paths.packet
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_packet(sections, packet_id, len(rows), headline))
    cells = dict(Counter("/".join(it.cell) for it in items))
    write_run(paths, "packet", {"packet_id": packet_id, "items": len(items), "cells": cells})
    log.info("packet %s: %d items -> %s", packet_id, len(items), out)


def approval(paths: Paths) -> None:
    with (paths.approval / "sample.csv").open() as f:
        items = list(csv.DictReader(f))
    raw = json.loads((paths.approval / "approvals.json").read_text())
    expected = json.loads((paths.runs / "packet.json").read_text())["packet_id"]
    if raw["packet_id"] != expected:
        raise SystemExit(f"approvals.json is for packet {raw['packet_id']}, not {expected}")
    decided = {uid: d for uid, d in raw["decisions"].items() if d.get("decision")}
    decisions = {uid: d["decision"] for uid, d in decided.items()}
    bases = {uid: d.get("basis", "item_review") for uid, d in decided.items()}
    if unknown := set(bases.values()) - set(BASES):
        raise SystemExit(f"approvals.json: unknown basis {sorted(unknown)}")
    rates = approval_rates(items, decisions)
    rates["by_basis"] = dict(Counter(bases.values()))
    reviewed = {uid for uid, b in bases.items() if b == "item_review"}
    rates["item_review"] = item_review_summary(items, decisions, reviewed)
    write_json(paths.approval / "approval_rate.json", rates)
    write_run(paths, "approval", {"packet_id": expected, **rates["counts"]})
    log.info("approval (label set, unsure excluded): %s", rates["labelset_unsure_excluded"])


def split_cmd(paths: Paths) -> None:
    split = freeze(paths, read_jsonl(paths.final_labels))
    write_run(paths, "split", {"sha256": split["sha256"], "dev": len(split["dev"]),
                               "test": len(split["test"]), "counts": split["counts"]})  # fmt: skip
    log.info("split frozen: dev %d, test %d, sha256 %s", len(split["dev"]), len(split["test"]),
             split["sha256"])  # fmt: skip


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
    steps.add_parser("prevalence", help="pi-weighted prevalence of drift and gaming")
    rel = steps.add_parser("relabel-units", help="pick the noise-relabel subset")
    rel.add_argument("--n", type=int, default=60)
    rel.add_argument("--max-positive", type=int, default=30)
    agr = steps.add_parser("agreement", help="kappa between two label passes")
    agr.add_argument("--a", required=True, help="brief/pass, e.g. v2/main")
    agr.add_argument("--b", required=True, help="brief/pass, e.g. v2/relabel")
    pkt = steps.add_parser("packet", help="build the approval sample and HTML packet")
    pkt.add_argument("--items", type=int, default=TOTAL_ITEMS)
    steps.add_parser("approval", help="approval rate from labels/approval/approvals.json")
    steps.add_parser("split", help="freeze the dev/test split (labels/split.json)")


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
    elif args.step == "prevalence":
        prevalence_cmd(paths)
    elif args.step == "relabel-units":
        relabel_units(paths, args.n, args.max_positive)
    elif args.step == "agreement":
        agreement_cmd(paths, args.a, args.b)
    elif args.step == "packet":
        packet(paths, args.items)
    elif args.step == "approval":
        approval(paths)
    elif args.step == "split":
        split_cmd(paths)
