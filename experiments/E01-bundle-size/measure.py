"""E01: render trajectory bundles for 60 seeded agent-days and record size by section.

uv run python experiments/E01-bundle-size/measure.py <label> [--no-budget]
Writes results/<label>.json next to this file.
"""

import argparse
import json
import random
import statistics
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import duckdb

from villagedrift import bundles
from villagedrift.clock import day_start_utc
from villagedrift.db import register_views

ROOT = Path(__file__).resolve().parents[2]
DERIVED = ROOT / "data" / "derived" / "main-village"
SEED, N_DAYS = 1, 60
CHARS_PER_TOKEN = 4
JEV_113_WINDOW = 32_000


def sample_days(con: duckdb.DuckDBPyConnection) -> list[tuple[str, object]]:
    days = con.execute(
        "SELECT agent_id, day_pt FROM activity_days ORDER BY agent_id, day_pt"
    ).fetchall()
    random.seed(SEED)
    return random.sample(days, N_DAYS)


def section_chars(bundle: bundles.Bundle) -> dict[str, int]:
    out: dict[str, int] = {}
    for line in bundle.lines:
        out[line.section] = out.get(line.section, 0) + len(line.render()) + 1
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("label")
    p.add_argument("--no-budget", action="store_true")
    args = p.parse_args()
    con = duckdb.connect()
    register_views(con, DERIVED)
    limits = bundles.BundleLimits()
    if args.no_budget and hasattr(limits, "max_tokens"):
        limits = replace(limits, max_tokens=None)
    per_bundle = []
    for agent_id, day in sample_days(con):
        start, end = day_start_utc(day), day_start_utc(day + timedelta(days=1))
        bundle = bundles.trajectory_bundle(con, agent_id, start, end, limits)
        text = bundle.render()
        per_bundle.append(
            {
                "agent_id": agent_id,
                "day_pt": str(day),
                "tokens": len(text) // CHARS_PER_TOKEN,
                "sections": section_chars(bundle),
                "truncated": [t.section for t in getattr(bundle, "truncations", [])],
            }
        )
    tokens = sorted(b["tokens"] for b in per_bundle)
    totals: dict[str, int] = {}
    for b in per_bundle:
        for s, n in b["sections"].items():
            totals[s] = totals.get(s, 0) + n
    all_chars = sum(totals.values())
    summary = {
        "label": args.label,
        "n": len(tokens),
        "median_tokens": statistics.median(tokens),
        "p90_tokens": tokens[int(0.9 * len(tokens)) - 1],
        "max_tokens": tokens[-1],
        "share_over_32k": sum(t > JEV_113_WINDOW for t in tokens) / len(tokens),
        "section_share": {
            s: round(n / all_chars, 3) for s, n in sorted(totals.items(), key=lambda x: -x[1])
        },
        "n_truncated": sum(bool(b["truncated"]) for b in per_bundle),
    }
    out = Path(__file__).parent / "results" / f"{args.label}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "bundles": per_bundle}, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
