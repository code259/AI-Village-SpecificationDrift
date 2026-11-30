"""`villagedrift mechanisms <analysis>`: Phase 2 trend analyses over the census database."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb

from villagedrift.census.commands import CENSUS_DB
from villagedrift.evalset.store import Paths, provenance, write_json
from villagedrift.mechanisms import prevalence

MECHANISMS = Path("mechanisms")
TEST_RESULTS = Path("experiments") / "E09-final-validation" / "results" / "test.json"
ANALYSES = {"prevalence": "M01-prevalence"}


def add_parser(sub: argparse._SubParsersAction) -> None:
    me = sub.add_parser("mechanisms", help="Phase 2 trend analyses (mechanisms/<dir>)")
    me.add_argument("--root", type=Path, default=Path.cwd(), help="repo root (default: cwd)")
    me.add_argument("analysis", choices=sorted(ANALYSES))


def census_provenance(con: duckdb.DuckDBPyConnection) -> dict:
    (rev, sha), *rest = con.execute(
        "SELECT DISTINCT dataset_revision, code_sha FROM agent_days").fetchall()  # fmt: skip
    if rest:
        raise SystemExit("census database mixes builds; rebuild it")
    return {"census_dataset_revision": rev, "census_code_sha": sha}


def run(args: argparse.Namespace) -> None:
    root = args.root.resolve()
    out_dir = root / MECHANISMS / ANALYSES[args.analysis]
    con = duckdb.connect(str(root / CENSUS_DB / "census.duckdb"), read_only=True)
    test = json.loads((root / TEST_RESULTS).read_text())
    result = prevalence.run(con, test, out_dir)
    write_json(out_dir / "results.json",
               {**provenance(Paths(root)), **census_provenance(con), **result})  # fmt: skip
    print(f"{args.analysis}: wrote {out_dir.relative_to(root)}")
