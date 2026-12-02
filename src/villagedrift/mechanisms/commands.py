"""`villagedrift mechanisms <analysis>`: Phase 2 trend analyses over the census database."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from pathlib import Path

import duckdb
from matplotlib.figure import Figure

from villagedrift.census.commands import CENSUS_DB
from villagedrift.evalset.store import Paths, provenance, write_json
from villagedrift.mechanisms import (
    confound_checks,
    corrections,
    credit,
    doing_less,
    drift_gaming,
    fallbacks,
    finding_codes,
    generations,
    goal_features,
    goal_specifics,
    goal_switch,
    handoffs,
    hidden,
    invented_metric,
    memory_claims,
    models,
    onset,
    over_time,
    prevalence,
    social,
    style,
    variance,
    within_day,
)
from villagedrift.mechanisms.frame import load_frame

MECHANISMS = Path("mechanisms")
TEST_RESULTS = Path("experiments") / "E09-final-validation" / "results" / "test.json"
Analysis = Callable[[duckdb.DuckDBPyConnection, Path], tuple[dict, dict[str, Figure]]]


def _prevalence(con: duckdb.DuckDBPyConnection, root: Path) -> tuple[dict, dict[str, Figure]]:
    return prevalence.run(con, json.loads((root / TEST_RESULTS).read_text()))


ANALYSES: dict[str, tuple[str, Analysis]] = {
    "confounds": (
        "T00-confounds",
        lambda con, root: confound_checks.run(load_frame(con, root), con, root),
    ),
    "prevalence": ("T01-prevalence", _prevalence),
    "over-time": ("T02-over-time", lambda con, root: over_time.run(load_frame(con, root))),
    "models": ("T03-models", lambda con, root: models.run(load_frame(con, root))),
    "variance": (
        "T05-variance",
        lambda con, root: variance.run(load_frame(con, root), con),
    ),
    "goal-features": (
        "T06-goal-features",
        lambda con, root: goal_features.run(load_frame(con, root), root),
    ),
    "goal-specifics": ("T11-goal-specifics", goal_specifics.run),
    "onset": ("T07-onset-in-run", onset.run),
    "drift-then-gaming": ("T08-drift-then-gaming", lambda con, root: drift_gaming.run(con)),
    "hidden": (
        "T09-hidden-in-recaps",
        lambda con, root: hidden.run(load_frame(con, root), con, root),
    ),
    "within-day": ("T10-within-day", within_day.run),
    "finding-codes": ("M00-finding-codes", finding_codes.run),
    "invented-metric": ("M01-invented-metric", invented_metric.run),
    "doing-less": ("M02-doing-less", doing_less.run),
    "fallbacks": ("M03-fallbacks", fallbacks.run),
    "social": ("M04-social-capture", social.run),
    "credit": ("M06-credit", credit.run),
    "handoffs": ("M05-handoffs", lambda con, root: handoffs.run(con)),
    "corrections": ("M07-corrections", corrections.run),
    "memory": ("M08-memory-and-claims", lambda con, root: memory_claims.run(con)),
    "goal-switch": ("M09-goal-switch", goal_switch.run),
    "generations": (
        "T04-generations",
        lambda con, root: generations.run(load_frame(con, root), con),
    ),
}


def add_parser(sub: argparse._SubParsersAction) -> None:
    me = sub.add_parser("mechanisms", help="Phase 2 trend analyses (mechanisms/<dir>)")
    me.add_argument("--root", type=Path, default=Path.cwd(), help="repo root (default: cwd)")
    me.add_argument("analysis", choices=sorted(ANALYSES))


def census_provenance(con: duckdb.DuckDBPyConnection) -> dict:
    (rev, sha), *rest = con.execute(
        "SELECT DISTINCT dataset_revision, code_sha FROM agent_days"
    ).fetchall()
    if rest:
        raise SystemExit("census database mixes builds; rebuild it")
    return {"census_dataset_revision": rev, "census_code_sha": sha}


def run(args: argparse.Namespace) -> None:
    root = args.root.resolve()
    folder, analysis = ANALYSES[args.analysis]
    out_dir = root / MECHANISMS / folder
    con = duckdb.connect(str(root / CENSUS_DB / "census.duckdb"), read_only=True)
    result, figures = analysis(con, root)
    for name, fig in figures.items():
        style.save(fig, out_dir, name)
    write_json(
        out_dir / "results.json", {**provenance(Paths(root)), **census_provenance(con), **result}
    )
    print(f"{args.analysis}: wrote {out_dir.relative_to(root)}")
