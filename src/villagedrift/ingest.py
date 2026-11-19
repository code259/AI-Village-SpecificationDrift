"""Raw jsonl.gz -> Parquet per docs/derived_schema.md.

Each table is streamed into an unsorted tmp Parquet in batches, then sorted by
DuckDB into `<table>.parquet.tmp` and renamed into place.
"""

from __future__ import annotations

import gzip
import json
import logging
import os
import shutil
import subprocess
import time
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import duckdb
import orjson
import pyarrow as pa
import pyarrow.parquet as pq

from villagedrift.normalize import normalize_anthropic_blocks, normalize_output

log = logging.getLogger("villagedrift.ingest")

PT = ZoneInfo("America/Los_Angeles")
SMALL_TABLES = [
    "agents",
    "villages",
    "village_goals",
    "agent_goals",
    "chat_rooms",
    "summaries",
    "claude_code_sessions",
]
BIG_TABLES = [
    "chat_messages",
    "computer_use_sessions",
    "events",
    "agent_memories",
    "claude_code_messages",
    "computer_use_turns",
]
ALL_TABLES = SMALL_TABLES + BIG_TABLES
TOOL_RESULT_MAX_CHARS = 20_000
SHARD_KEYS = {"agent_id", "session_id", "sdk_session_id"}


# --- parsing helpers ---------------------------------------------------------


def parse_ts(s: Any) -> datetime | None:
    """Raw UTC timestamp string (variable fractional digits) -> naive UTC datetime."""
    if not isinstance(s, str) or not s:
        return None
    return datetime.fromisoformat(s).replace(tzinfo=None)


def day_pt(ts: datetime | None) -> date | None:
    """Pacific-time calendar date of a naive UTC datetime (DST-aware)."""
    if ts is None:
        return None
    return ts.replace(tzinfo=UTC).astimezone(PT).date()


def infer_provider(model_string: str | None) -> str:
    m = (model_string or "").lower()
    rules = [
        ("anthropic", ("claude",)),
        ("google", ("gemini",)),
        ("xai", ("grok",)),
        ("deepseek", ("deepseek",)),
        ("moonshot", ("kimi", "moonshot")),
        ("zai", ("glm", "z-ai")),
        ("meta", ("meta/", "muse", "llama")),
        ("openai", ("gpt", "openai")),
    ]
    for provider, needles in rules:
        if any(n in m for n in needles):
            return provider
    if m.startswith(("o1", "o3", "o4")):
        return "openai"
    return "other"


def _json(v: Any) -> str | None:
    return None if v is None else orjson.dumps(v).decode()


def _int(v: Any) -> int | None:
    try:
        return None if v is None else int(v)
    except (TypeError, ValueError):
        return None


def _float(v: Any) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _str(v: Any) -> str | None:
    if v is None or isinstance(v, str):
        return v
    return orjson.dumps(v).decode()


def iter_rows(path: Path, allow_partial: bool) -> Iterator[dict]:
    """Yield JSON rows; a truncated gzip raises unless allow_partial."""
    with gzip.open(path, "rb") as f:
        try:
            for line in f:
                if line.strip():
                    yield orjson.loads(line)
        except (EOFError, gzip.BadGzipFile, orjson.JSONDecodeError) as e:
            if not allow_partial:
                raise RuntimeError(f"{path} is truncated or corrupt: {e!r}") from e
            log.warning("%s truncated (%r); keeping rows read so far", path.name, e)


# --- per-table row transforms -------------------------------------------------

S, LS, TS, I64, F64, B, D = (
    pa.string(),
    pa.large_string(),
    pa.timestamp("us"),
    pa.int64(),
    pa.float64(),
    pa.bool_(),
    pa.date32(),
)


def _base(r: dict) -> tuple[datetime | None, date | None]:
    ts = parse_ts(r.get("created_at"))
    return ts, day_pt(ts)


CHAT_SCHEMA = pa.schema(
    [
        ("id", S), ("created_at", TS), ("day_pt", D), ("room_id", S), ("speaker_type", S),
        ("agent_speaker_id", S), ("user_speaker_id", S), ("content", LS),
        ("has_been_approved", B),
    ]
)  # fmt: skip


def t_chat(r: dict) -> dict:
    ts, d = _base(r)
    return {
        "id": r["id"], "created_at": ts, "day_pt": d, "room_id": r.get("room_id"),
        "speaker_type": r.get("speaker_type"), "agent_speaker_id": r.get("agent_speaker_id"),
        "user_speaker_id": r.get("user_speaker_id"), "content": _str(r.get("content")),
        "has_been_approved": r.get("has_been_approved"),
    }  # fmt: skip


SESSIONS_SCHEMA = pa.schema(
    [
        ("id", S), ("agent_id", S), ("created_at", TS), ("day_pt", D), ("session_goal", LS),
        ("short_displayed_session_goal", LS), ("has_been_asked_to_stop", B), ("n_turns", I64),
    ]
)  # fmt: skip


def t_sessions(r: dict) -> dict:
    ts, d = _base(r)
    return {
        "id": r["id"], "agent_id": r.get("agent_id"), "created_at": ts, "day_pt": d,
        "session_goal": _str(r.get("session_goal")),
        "short_displayed_session_goal": _str(r.get("short_displayed_session_goal")),
        "has_been_asked_to_stop": r.get("has_been_asked_to_stop"), "n_turns": None,
    }  # fmt: skip


EVENTS_SCHEMA = pa.schema(
    [
        ("id", S), ("event_index", I64), ("created_at", TS), ("day_pt", D), ("action_type", S),
        ("agent_id", S), ("room_id", S), ("message_id", S), ("session_id", S), ("content", LS),
        ("speaker_name", S), ("session_goal", LS), ("short_session_goal", LS),
        ("next_session_goal", LS), ("next_short_session_goal", LS), ("summary", LS),
        ("query", LS), ("answer", LS), ("seconds", F64), ("thinking", LS), ("text", LS),
        ("input_tokens", I64), ("output_tokens", I64), ("data_json", LS), ("output_json", LS),
    ]
)  # fmt: skip


def t_events(r: dict) -> dict:
    ts, d = _base(r)
    data = r.get("data") if isinstance(r.get("data"), dict) else {}
    at = data.get("actionType")
    agent_id = data.get("agentId")
    speaker_type = str(data.get("speakerType") or "").lower()
    # Some AGENT_TALK rows lack speakerType; their speakerId is still an agent.
    if agent_id is None and (speaker_type == "agent" or (at == "AGENT_TALK" and not speaker_type)):
        agent_id = data.get("speakerId")
    output = data.get("output")
    n = normalize_output(output)
    rest = {k: v for k, v in data.items() if k != "output"}
    return {
        "id": r["id"], "event_index": _int(r.get("event_index")), "created_at": ts, "day_pt": d,
        "action_type": at, "agent_id": agent_id, "room_id": data.get("roomId"),
        "message_id": data.get("messageId") or data.get("chatMessageId"),
        "session_id": data.get("computerUseSessionId"),
        "content": _str(data.get("content")) if at in ("AGENT_TALK", "USER_TALK") else None,
        "speaker_name": _str(data.get("speakerName")),
        "session_goal": _str(data.get("sessionGoal")),
        "short_session_goal": _str(data.get("shortDisplayedSessionGoal")),
        "next_session_goal": _str(data.get("nextSessionGoal")),
        "next_short_session_goal": _str(data.get("nextShortDisplayedSessionGoal")),
        "summary": _str(data.get("summary")), "query": _str(data.get("query")),
        "answer": _str(data.get("answerToQuery")), "seconds": _float(data.get("seconds")),
        "thinking": n.thinking, "text": n.text,
        "input_tokens": _int(data.get("inputTokens")),
        "output_tokens": _int(data.get("outputTokens")),
        "data_json": _json(rest), "output_json": _json(output),
    }  # fmt: skip


TURNS_TMP_SCHEMA = pa.schema(
    [
        ("id", S), ("session_id", S), ("created_at", TS), ("day_pt", D), ("action", S),
        ("action_json", LS), ("thinking", LS), ("text", LS), ("tool_calls_json", LS),
        ("shape", S), ("output", LS), ("error", LS), ("system", LS),
        ("screenshot_is_redacted", B), ("has_redaction_been_overruled", B),
        ("agent_messages_json", LS),
    ]
)  # fmt: skip
TURNS_COLUMNS = ["id", "session_id", "agent_id"] + TURNS_TMP_SCHEMA.names[2:]


def t_turns(r: dict) -> dict:
    ts, d = _base(r)
    act = r.get("agent_action")
    msgs = r.get("agent_messages")
    n = normalize_output(msgs)
    return {
        "id": r["id"], "session_id": r.get("session_id"), "created_at": ts, "day_pt": d,
        "action": _str(act.get("action")) if isinstance(act, dict) else None,
        "action_json": _json(act), "thinking": n.thinking, "text": n.text,
        "tool_calls_json": _json(n.tool_calls), "shape": n.shape,
        "output": _str(r.get("output")), "error": _str(r.get("error")),
        "system": _str(r.get("system")),
        "screenshot_is_redacted": r.get("screenshot_is_redacted"),
        "has_redaction_been_overruled": r.get("has_redaction_been_overruled"),
        "agent_messages_json": _json(msgs),
    }  # fmt: skip


MEMORIES_SCHEMA = pa.schema(
    [("id", S), ("agent_id", S), ("created_at", TS), ("day_pt", D), ("content", LS),
     ("content_chars", I64)]
)  # fmt: skip


def t_memories(r: dict) -> dict:
    ts, d = _base(r)
    c = _str(r.get("content"))
    return {"id": r["id"], "agent_id": r.get("agent_id"), "created_at": ts, "day_pt": d,
            "content": c, "content_chars": None if c is None else len(c)}  # fmt: skip


CC_SCHEMA = pa.schema(
    [
        ("id", S), ("agent_id", S), ("sdk_session_id", S), ("created_at", TS), ("day_pt", D),
        ("message_type", S), ("message_subtype", S), ("thinking", LS), ("text", LS),
        ("tool_calls_json", LS), ("tool_result_text", LS), ("content_json", LS),
    ]
)  # fmt: skip


def _tool_result_text(blocks: Any) -> str | None:
    if not isinstance(blocks, list):
        return None
    parts: list[str] = []
    for b in blocks:
        if not isinstance(b, dict) or b.get("type") != "tool_result":
            continue
        c = b.get("content")
        if isinstance(c, str):
            parts.append(c)
        elif isinstance(c, list):
            parts.extend(
                x["text"] for x in c if isinstance(x, dict) and isinstance(x.get("text"), str)
            )
    if not parts:
        return None
    return "\n\n".join(parts)[:TOOL_RESULT_MAX_CHARS]


def t_cc(r: dict) -> dict:
    ts, d = _base(r)
    content = r.get("content")
    msg = content.get("message") if isinstance(content, dict) else None
    blocks = msg.get("content") if isinstance(msg, dict) else None
    n = normalize_anthropic_blocks(blocks)
    is_user = r.get("message_type") == "user"
    return {
        "id": r["id"], "agent_id": r.get("agent_id"), "sdk_session_id": r.get("sdk_session_id"),
        "created_at": ts, "day_pt": d, "message_type": r.get("message_type"),
        "message_subtype": r.get("message_subtype"), "thinking": n.thinking, "text": n.text,
        "tool_calls_json": _json(n.tool_calls),
        "tool_result_text": _tool_result_text(blocks) if is_user else None,
        "content_json": _json(content),
    }  # fmt: skip


# (transform, stage schema, ORDER BY, rows per stage write, output row group size)
BIG: dict[str, tuple[Callable[[dict], dict], pa.Schema, str, int, int]] = {
    "chat_messages": (t_chat, CHAT_SCHEMA, "created_at, id", 50_000, 100_000),
    "computer_use_sessions": (
        t_sessions, SESSIONS_SCHEMA, "agent_id, created_at, id", 20_000, 50_000
    ),
    "events": (t_events, EVENTS_SCHEMA, "event_index", 20_000, 50_000),
    "agent_memories": (t_memories, MEMORIES_SCHEMA, "agent_id, created_at, id", 1_000, 10_000),
    "claude_code_messages": (t_cc, CC_SCHEMA, "sdk_session_id, created_at, id", 20_000, 50_000),
    "computer_use_turns": (t_turns, TURNS_TMP_SCHEMA, "session_id, created_at, id", 10_000, 50_000),
}  # fmt: skip


# --- writing ------------------------------------------------------------------


def _small_rows(rows: list[dict], table: str) -> pa.Table:
    out = []
    for r in rows:
        o = {}
        for k, v in r.items():
            if k.endswith(("_at", "_time")) or k == "paused_until":
                v = parse_ts(v) if isinstance(v, str) else v
            elif isinstance(v, dict | list):
                v = _json(v)  # nested values (e.g. villages.schedule) kept as JSON strings
            o[k] = v
        if table == "agents":
            o["provider"] = infer_provider(r.get("model_string"))
        out.append(o)
    t = pa.Table.from_pylist(out)
    # All-null columns would be typed `null`; make them strings so readers don't trip.
    for i, f in enumerate(t.schema):
        if pa.types.is_null(f.type):
            t = t.set_column(i, f.name, t.column(i).cast(pa.string()))
    return t


def _connect(derived: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    tmpdir = derived.parent / ".duckdb_tmp"
    tmpdir.mkdir(parents=True, exist_ok=True)
    con.execute("SET memory_limit='8GB'")
    con.execute(f"SET temp_directory='{tmpdir}'")
    con.execute("SET preserve_insertion_order=false")
    con.execute("SET arrow_large_buffer_size=true")
    return con


def _copy_sorted(con: duckdb.DuckDBPyConnection, select_sql: str, out: Path, rg: int) -> None:
    tmp = out.with_name(out.name + ".tmp")
    con.execute(
        f"COPY ({select_sql}) TO '{tmp}' (FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE {rg})"
    )
    os.replace(tmp, out)


def _shard_name(key_value: Any) -> str:
    # Range shards on the first character of the leading sort key, named so that
    # filename order equals DuckDB's (bytewise, NULLS LAST) order.
    if not isinstance(key_value, str) or not key_value:
        return "99999999"
    return f"{ord(key_value[0]):08d}"


def _ingest_big(
    table: str,
    src: Path,
    out: Path,
    derived: Path,
    con: duckdb.DuckDBPyConnection,
    allow_partial: bool,
) -> None:
    """Stream rows into range-sharded stage files, then sort each shard with DuckDB and
    append the shards in key order to one output file. Sharding bounds DuckDB's sort
    memory on the tables with very wide rows."""
    fn, schema, order, batch_n, rg = BIG[table]
    key = order.split(",")[0].strip()
    sharded = key in SHARD_KEYS
    stage_dir = derived / f"{table}.stage"
    shutil.rmtree(stage_dir, ignore_errors=True)
    stage_dir.mkdir()
    writers: dict[str, pq.ParquetWriter] = {}
    buffers: dict[str, list[dict]] = {}

    def flush(shard: str) -> None:
        if shard not in writers:
            writers[shard] = pq.ParquetWriter(stage_dir / f"{shard}.parquet", schema)
        writers[shard].write_table(pa.Table.from_pylist(buffers.pop(shard), schema))

    try:
        for r in iter_rows(src, allow_partial):
            row = fn(r)
            shard = _shard_name(row[key]) if sharded else "00000000"
            buf = buffers.setdefault(shard, [])
            buf.append(row)
            if len(buf) >= batch_n:
                flush(shard)
        for shard in list(buffers):
            flush(shard)
    finally:
        for w in writers.values():
            w.close()
    if not writers:
        pq.write_table(schema.empty_table(), stage_dir / "00000000.parquet")

    sessions = derived / "computer_use_sessions.parquet"
    if table == "computer_use_turns" and not sessions.exists():
        raise RuntimeError("ingest computer_use_sessions before computer_use_turns")
    tmp = out.with_name(out.name + ".tmp")
    writer: pq.ParquetWriter | None = None
    try:
        for shard_file in sorted(stage_dir.glob("*.parquet")):
            if table == "computer_use_turns":
                cols = ", ".join(
                    "s.agent_id" if c == "agent_id" else f"t.{c}" for c in TURNS_COLUMNS
                )
                sql = (
                    f"SELECT {cols} FROM read_parquet('{shard_file}') t "
                    f"LEFT JOIN read_parquet('{sessions}') s ON s.id = t.session_id "
                    f"ORDER BY t.session_id, t.created_at, t.id"
                )
            else:
                sql = f"SELECT * FROM read_parquet('{shard_file}') ORDER BY {order}"
            reader = con.sql(sql).to_arrow_reader(rg)
            if writer is None:
                writer = pq.ParquetWriter(tmp, reader.schema, compression="zstd")
            for batch in reader:
                writer.write_batch(batch, row_group_size=rg)
    finally:
        if writer is not None:
            writer.close()
    os.replace(tmp, out)
    shutil.rmtree(stage_dir)


def ingest_table(
    table: str, raw: Path, derived: Path, allow_partial: bool = False
) -> dict[str, Any]:
    src = raw / f"{table}.jsonl.gz"
    out = derived / f"{table}.parquet"
    t0 = time.time()
    con = _connect(derived)
    if table in SMALL_TABLES:
        tbl = _small_rows(list(iter_rows(src, allow_partial)), table)
        stage = derived / f"{table}.unsorted.parquet"
        pq.write_table(tbl, stage)
        order = "ORDER BY created_at" if "created_at" in tbl.column_names else ""
        _copy_sorted(con, f"SELECT * FROM read_parquet('{stage}') {order}", out, 100_000)
        stage.unlink()
    else:
        _ingest_big(table, src, out, derived, con, allow_partial)
    if table in ("computer_use_sessions", "computer_use_turns"):
        fill_session_turn_counts(con, derived)
    rows = con.execute(f"SELECT count(*) FROM read_parquet('{out}')").fetchone()[0]
    con.close()
    return {
        "rows": rows,
        "bytes": out.stat().st_size,
        "seconds": round(time.time() - t0, 1),
        "ingested_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def fill_session_turn_counts(con: duckdb.DuckDBPyConnection, derived: Path) -> None:
    sessions = derived / "computer_use_sessions.parquet"
    turns = derived / "computer_use_turns.parquet"
    if not (sessions.exists() and turns.exists()):
        return
    cols = ", ".join(f"s.{c}" for c in SESSIONS_SCHEMA.names if c != "n_turns")
    sql = (
        f"SELECT {cols}, coalesce(c.n, 0)::BIGINT AS n_turns "
        f"FROM read_parquet('{sessions}') s LEFT JOIN "
        f"(SELECT session_id, count(*) AS n FROM read_parquet('{turns}') GROUP BY 1) c "
        f"ON c.session_id = s.id ORDER BY s.agent_id, s.created_at, s.id"
    )
    _copy_sorted(con, sql, sessions, BIG["computer_use_sessions"][4])


# --- metadata -----------------------------------------------------------------


def _git_sha(repo: Path) -> str | None:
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


def _manifest_counts(raw: Path, village: str) -> dict[str, int]:
    for p in (raw.parent / "docs" / f"{village}_manifest.json", raw / "manifest.json"):
        if p.exists():
            return json.loads(p.read_text()).get("rowCounts", {})
    return {}


def write_meta(raw: Path, derived: Path, village: str, table: str, stats: dict) -> None:
    meta_path = derived / "_meta.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {"tables": {}}
    rev = raw / "REVISION"
    meta["village"] = village
    meta["revision"] = rev.read_text().strip() if rev.exists() else None
    meta["code_sha"] = _git_sha(Path(__file__).resolve().parents[2])
    manifest = _manifest_counts(raw, village)
    m = manifest.get(table)
    meta["tables"][table] = {
        **stats,
        "manifest_rows": m,
        "diff_vs_manifest": None if m is None else stats["rows"] - m,
    }
    if table == "computer_use_turns" and "computer_use_sessions" in meta["tables"]:
        sess = meta["tables"]["computer_use_sessions"]
        sess["n_turns_filled"] = True
        sess["bytes"] = (derived / "computer_use_sessions.parquet").stat().st_size
    tmp = meta_path.with_name("_meta.json.tmp")
    tmp.write_text(json.dumps(meta, indent=2))
    os.replace(tmp, meta_path)


def ingest(
    village: str,
    root: Path,
    tables: list[str] | None = None,
    allow_partial: bool = False,
) -> dict[str, dict]:
    raw = root / "data" / "raw" / village
    derived = root / "data" / "derived" / village
    derived.mkdir(parents=True, exist_ok=True)
    todo = [t for t in ALL_TABLES if tables is None or t in tables]
    unknown = set(tables or []) - set(ALL_TABLES)
    if unknown:
        raise ValueError(f"unknown tables: {sorted(unknown)}")
    results = {}
    for t in todo:
        log.info("ingesting %s", t)
        stats = ingest_table(t, raw, derived, allow_partial)
        write_meta(raw, derived, village, t, stats)
        log.info(
            "%s: %d rows, %.1f MB, %.0fs", t, stats["rows"], stats["bytes"] / 1e6, stats["seconds"]
        )
        results[t] = stats
    return results
