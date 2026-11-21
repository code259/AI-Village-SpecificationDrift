"""Build the derived analysis tables from the ingested Parquet (docs/derived_schema.md).

Builders run in dependency order; each writes `<table>.parquet` atomically next to its
inputs and records its stats under `derived` in `_meta.json`.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from villagedrift import activity, memory_diffs, scaffold, sessions, spec
from villagedrift.db import connect, git_sha, register_views

log = logging.getLogger("villagedrift.derive")

Builder = Callable[[duckdb.DuckDBPyConnection, Path], None]


def _memory_diffs(_con: duckdb.DuckDBPyConnection, out: Path) -> None:
    memory_diffs.build(out.parent / "agent_memories.parquet", out)


# Dependency order: sessions_enriched reads memory_diffs; spec_assignments reads activity_days.
BUILDERS: dict[str, Builder] = {
    "memory_diffs": _memory_diffs,
    "activity_days": activity.build,
    "scaffold_events": scaffold.build,
    "sessions_enriched": sessions.build,
    "spec_assignments": spec.build,
}
DERIVED_TABLES = list(BUILDERS)


def _record_meta(derived: Path, table: str, stats: dict) -> None:
    meta_path = derived / "_meta.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    meta.setdefault("derived", {})[table] = stats
    tmp = meta_path.with_name("_meta.json.tmp")
    tmp.write_text(json.dumps(meta, indent=2))
    os.replace(tmp, meta_path)


def derive(village: str, root: Path, tables: list[str] | None = None) -> dict[str, dict]:
    unknown = set(tables or []) - set(DERIVED_TABLES)
    if unknown:
        raise ValueError(f"unknown derived tables: {sorted(unknown)}")
    derived = root / "data" / "derived" / village
    con = connect(derived)
    code_sha = git_sha(Path(__file__).resolve().parents[2])
    results = {}
    for table in [t for t in DERIVED_TABLES if tables is None or t in tables]:
        register_views(con, derived)
        log.info("building %s", table)
        out = derived / f"{table}.parquet"
        t0 = time.time()
        BUILDERS[table](con, out)
        rows = con.execute(f"SELECT count(*) FROM read_parquet('{out}')").fetchone()[0]
        stats = {
            "rows": rows,
            "bytes": out.stat().st_size,
            "seconds": round(time.time() - t0, 1),
            "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "code_sha": code_sha,
        }
        _record_meta(derived, table, stats)
        log.info("%s: %d rows, %.1f MB, %.0fs", table, rows, stats["bytes"] / 1e6, stats["seconds"])
        results[table] = stats
    con.close()
    return results
