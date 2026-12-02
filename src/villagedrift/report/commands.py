"""`villagedrift report-figures`: the report's two figures, into `report/figures/`."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import duckdb

from villagedrift.census.commands import CENSUS_DB
from villagedrift.report import printing, timeline, trends

OUT = Path("report") / "figures"


def add_parser(sub: argparse._SubParsersAction) -> None:
    rf = sub.add_parser("report-figures", help="the report's figures (report/figures)")
    rf.add_argument("--root", type=Path, default=Path.cwd(), help="repo root (default: cwd)")


def run(args: argparse.Namespace) -> None:
    logging.getLogger("fontTools").setLevel(logging.WARNING)  # PDF font subsetting chatter
    root = args.root.resolve()
    con = duckdb.connect(str(root / CENSUS_DB / "census.duckdb"), read_only=True)
    printing.save(trends.run(root), root / OUT, "fig1")
    printing.save(timeline.plot(root, con), root / OUT, "fig2")
    print(f"report-figures: wrote {OUT}")
