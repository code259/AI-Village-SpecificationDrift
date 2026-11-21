"""DuckDB helpers shared by ingest and the derived-table builders."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

MEMORY_LIMIT = "8GB"


def connect(derived: Path) -> duckdb.DuckDBPyConnection:
    """A connection that spills to `<derived>/../.duckdb_tmp` instead of exhausting RAM."""
    con = duckdb.connect()
    tmpdir = derived.parent / ".duckdb_tmp"
    tmpdir.mkdir(parents=True, exist_ok=True)
    con.execute(f"SET memory_limit='{MEMORY_LIMIT}'")
    con.execute(f"SET temp_directory='{tmpdir}'")
    con.execute("SET preserve_insertion_order=false")
    con.execute("SET arrow_large_buffer_size=true")
    return con


def register_views(con: duckdb.DuckDBPyConnection, derived: Path) -> None:
    """One view per `<table>.parquet` in `derived`, named after the table."""
    for path in sorted(derived.glob("*.parquet")):
        con.execute(f"CREATE OR REPLACE VIEW {path.stem} AS SELECT * FROM read_parquet('{path}')")


def copy_sorted(con: duckdb.DuckDBPyConnection, select_sql: str, out: Path, rg: int) -> None:
    """Write a query to Parquet via a tmp file, then rename into place (atomic)."""
    tmp = out.with_name(out.name + ".tmp")
    con.execute(
        f"COPY ({select_sql}) TO '{tmp}' (FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE {rg})"
    )
    os.replace(tmp, out)


def write_table(table: pa.Table, out: Path) -> None:
    """Write an Arrow table to Parquet via a tmp file, then rename into place (atomic)."""
    tmp = out.with_name(out.name + ".tmp")
    pq.write_table(table, tmp, compression="zstd")
    os.replace(tmp, out)


def git_sha(repo: Path) -> str | None:
    """HEAD sha, suffixed `-dirty` if `src/` has uncommitted changes."""
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--", "src"], cwd=repo, capture_output=True, text=True
        ).stdout.strip()
        return sha + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return None
