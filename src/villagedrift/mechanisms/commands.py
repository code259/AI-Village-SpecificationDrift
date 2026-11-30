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
from villagedrift.mechanisms import generations, models, over_time, prevalence, style
from villagedrift.mechanisms.frame import load_frame

MECHANISMS = Path("mechanisms")
TEST_RESULTS = Path("experiments") / "E09-final-validation" / "results" / "test.json"
Analysis = Callable[[duckdb.DuckDBPyConnection, Path], tuple[dict, dict[str, Figure]]]


def _prevalence(con: duckdb.DuckDBPyConnection, root: Path) -> tuple[dict, dict[str, Figure]]:
    return prevalence.run(con, json.loads((root / TEST_RESULTS).read_text()))


ANALYSES: dict[str, tuple[str, Analysis]] = {
    "prevalence": ("M01-prevalence", _prevalence),
    "over-time": ("M02-over-time", lambda con, root: over_time.run(load_frame(con, root))),
    "models": ("M03-models", lambda con, root: models.run(load_frame(con, root))),
    "generations": (
        "M04-generations",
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
