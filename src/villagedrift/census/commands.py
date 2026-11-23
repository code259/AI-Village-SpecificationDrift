"""`villagedrift census ...`: E05 batch files, run starts, verification and integrity.

Only dev units are ever batched: test stays sealed.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from villagedrift.census import runs
from villagedrift.census.evaluate import evaluate_all
from villagedrift.evalset.commands import _connect
from villagedrift.evalset.labelling import make_batches, verify_pass
from villagedrift.evalset.split import load_split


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


def add_parser(sub: argparse._SubParsersAction) -> None:
    ce = sub.add_parser("census", help="census-labeller runs (experiments/E05-census-labeller)")
    ce.add_argument("--root", type=Path, default=Path.cwd(), help="repo root (default: cwd)")
    steps = ce.add_subparsers(dest="step", required=True)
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


def run(args: argparse.Namespace) -> None:
    paths = runs.experiment_paths(args.root.resolve())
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
