"""`villagedrift census ...`: E05 arm commands (`batches`, `start`, `verify`, `evaluate`) and
the pipeline commands over `<exp>/pipeline.json` tiers (`next`, `finish`, `status`, `pack`).
`integrity` covers both.

E05 batches only dev units. Pipeline tiers batch whatever unit set their config names; test
labels are never read by any of these commands.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from villagedrift.census import dispatch, pipeline, runs
from villagedrift.census.config import load_pipeline
from villagedrift.census.evaluate import evaluate_all
from villagedrift.census.runs import ExperimentPaths
from villagedrift.evalset.commands import _connect
from villagedrift.evalset.labelling import make_batches, verify_pass
from villagedrift.evalset.split import load_split
from villagedrift.evalset.store import write_json


def batches(paths: runs.ExperimentPaths, arm_name: str, round_name: str) -> None:
    a = runs.arm(arm_name)
    header = {"model": a.model, "reasoning_effort": a.effort}
    dev = sorted(load_split(paths)["dev"])
    for p in make_batches(paths, runs.BRIEF, a.name, a.batch_size, round_name, dev, header):
        print(p.relative_to(paths.root))


def start(paths: runs.ExperimentPaths, arm_name: str, batch: Path) -> None:
    """Log the run start and print the task text to delegate."""
    batch = batch.resolve()
    runs.log_start(paths, runs.arm(arm_name), batch)
    print(runs.task_text(paths, batch))


def verify(paths: runs.ExperimentPaths, arm_name: str, quarantine: bool) -> None:
    results = verify_pass(_connect(paths), paths, runs.BRIEF, arm_name, quarantine)
    failed = [r for r in results if not r.ok]
    for r in failed:
        extra = f" (+{len(r.errors) - 1})" if r.errors[1:] else ""
        print(f"FAIL {r.unit_id}: {r.errors[0]}{extra}")
    print(f"{arm_name}: {len(results) - len(failed)}/{len(results)} labels pass")


def integrity(paths: runs.ExperimentPaths) -> None:
    problems = runs.integrity_problems(paths)
    for p in problems:
        print(p)
    if problems:
        raise SystemExit(1)
    print("integrity OK")


def evaluate(paths: runs.ExperimentPaths, arm_names: list[str], chosen: str | None) -> None:
    decisions = evaluate_all(paths, arm_names, chosen)["decisions"]
    print(json.dumps({k: v for k, v in decisions.items() if k != "vs_best"}, indent=1))


def next_cmd(root: Path, exp: Path, tier: str, max_runs: int | None) -> None:
    """Start the runs the concurrency cap allows; one JSON line per run to delegate."""
    started = dispatch.next_runs(pipeline.context(root, exp, tier), dispatch.now_utc(), max_runs)
    for run in started:
        print(json.dumps(run))
    if not started:
        print(json.dumps(dispatch.status(pipeline.context(root, exp, tier), dispatch.now_utc())))


def finish_cmd(root: Path, exp: Path, tier: str, run_id: str, outcome: str, note: str) -> None:
    event = dispatch.finish(pipeline.context(root, exp, tier), run_id, outcome,
                            dispatch.now_utc(), note)  # fmt: skip
    print(json.dumps({k: event[k] for k in ("run_id", "outcome", "unit_outcomes")}))


def status_cmd(root: Path, exp: Path, tier: str | None) -> None:
    pl = load_pipeline(root, exp)
    names = [tier] if tier else list(pl.tiers)
    now = dispatch.now_utc()
    tiers = {n: dispatch.status(pipeline.context(root, exp, n), now) for n in names}
    report = {"at": now.isoformat(timespec="seconds"), "tiers": tiers}
    if tier is None:
        write_json(root / exp / "status.json", report)
    cols = ("units", "done", "reused", "in_flight", "queued", "backoff", "stuck",
            "infra_failures", "label_failures", "fail_closed")  # fmt: skip
    print(f"{'tier':24}" + "".join(f"{c[:9]:>10}" for c in cols) + "  pos.rate  min/unit  eta h")
    for n, st in report["tiers"].items():
        if not st.get("materialised", True):
            print(f"{n:24}  (unit set not materialised: upstream not complete)")
            continue
        fmt = lambda v: "-" if v is None else f"{v:.2f}"  # noqa: E731
        print(f"{n:24}" + "".join(f"{st[c]:>10}" for c in cols)
              + f"  {fmt(st['positive_rate']):>8}  {fmt(st['agent_minutes_per_unit']):>8}"
              + f"  {fmt(st['eta_hours']):>5}")  # fmt: skip


def pack_cmd(root: Path, exp: Path, tier: str, uid: str) -> None:
    print(pipeline.pack(pipeline.context(root, exp, tier), uid), end="")


def add_parser(sub: argparse._SubParsersAction) -> None:
    ce = sub.add_parser("census", help="census tiers (E05 arms; pipeline tiers with --exp)")
    ce.add_argument("--root", type=Path, default=Path.cwd(), help="repo root (default: cwd)")
    ce.add_argument("--exp", type=Path, help="experiment dir with pipeline.json (pipeline steps)")
    steps = ce.add_subparsers(dest="step", required=True)
    nxt = steps.add_parser("next", help="start the runs the concurrency cap allows")
    nxt.add_argument("--tier", required=True)
    nxt.add_argument("--max", dest="max_runs", type=int, help="start at most this many runs")
    fin = steps.add_parser("finish", help="verify a run's files and log its end")
    fin.add_argument("--tier", required=True)
    fin.add_argument("--run", required=True)
    fin.add_argument("--outcome", required=True, choices=sorted(dispatch.OUTCOMES))
    fin.add_argument("--note", default="")
    sta = steps.add_parser("status", help="per-tier progress; writes <exp>/status.json")
    sta.add_argument("--tier")
    pck = steps.add_parser("pack", help="print an exclusion-check evidence pack")
    pck.add_argument("--tier", required=True)
    pck.add_argument("--unit", required=True)
    bat = steps.add_parser("batches", help="write batch files of dev units still to label")
    bat.add_argument("--arm", required=True)
    bat.add_argument("--round", dest="round_name", required=True)
    st = steps.add_parser("start", help="log a run start and print its task text")
    st.add_argument("--arm", required=True)
    st.add_argument("--batch", type=Path, required=True)
    ver = steps.add_parser("verify", help="verify an arm's labels")
    ver.add_argument("--arm", required=True)
    ver.add_argument("--quarantine", action="store_true", help="move failing files to failed/")
    steps.add_parser("integrity", help="derived data unchanged, git changes only in outputs")
    ev = steps.add_parser("evaluate", help="E05 metrics, gate comparison, timing, decisions")
    ev.add_argument("--arms", required=True, help="comma-separated arm names")
    ev.add_argument("--chosen", help="chosen arm, for the error-reading sample")


PIPELINE_STEPS = ("next", "finish", "status", "pack")


def run(args: argparse.Namespace) -> None:
    root = args.root.resolve()
    if args.step in PIPELINE_STEPS:
        if args.exp is None:
            raise SystemExit(f"census {args.step} needs --exp <experiment dir>")
        run_pipeline_step(root, args)
        return
    paths = runs.experiment_paths(root)
    if args.exp is not None:
        paths = ExperimentPaths(root, root / args.exp)
    if args.step == "batches":
        batches(paths, args.arm, args.round_name)
    elif args.step == "start":
        start(paths, args.arm, args.batch)
    elif args.step == "verify":
        verify(paths, args.arm, args.quarantine)
    elif args.step == "integrity":
        integrity(paths)
    elif args.step == "evaluate":
        evaluate(paths, args.arms.split(","), args.chosen)


def run_pipeline_step(root: Path, args: argparse.Namespace) -> None:
    exp = args.exp
    if args.step == "next":
        next_cmd(root, exp, args.tier, args.max_runs)
    elif args.step == "finish":
        finish_cmd(root, exp, args.tier, args.run, args.outcome, args.note)
    elif args.step == "status":
        status_cmd(root, exp, args.tier)
    elif args.step == "pack":
        pack_cmd(root, exp, args.tier, args.unit)
