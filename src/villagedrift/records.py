"""Look up one dataset record by `table:id`: its owner, time and quotable text.

Labellers print records with `villagedrift record`, and the quote verifier reads them through
the same `RECORD_TABLES` map, so a quote copied from that output is checked against exactly
the text that was shown.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

import duckdb


@dataclass(frozen=True)
class RecordTable:
    key: str  # id column
    owner: str | None  # column holding the acting agent's id (None: no agent owner)
    time: str  # timestamp column used for chronology checks
    text: tuple[str, ...]  # columns a quote may come from


# AI Digest's `summaries` are secondary narration, not agent records: never citable.
RECORD_TABLES: dict[str, RecordTable] = {
    "events": RecordTable(
        "id", "agent_id", "created_at",
        ("content", "session_goal", "short_session_goal", "next_session_goal",
         "next_short_session_goal", "summary", "thinking", "text", "query", "answer"),
    ),
    "computer_use_turns": RecordTable(
        "id", "agent_id", "created_at",
        ("thinking", "text", "output", "error", "tool_calls_json", "action_json"),
    ),
    "computer_use_sessions": RecordTable(
        "id", "agent_id", "created_at", ("session_goal", "short_displayed_session_goal")
    ),
    "sessions_enriched": RecordTable(
        "session_id", "agent_id", "created_at",
        ("goal", "short_goal", "stop_summary", "handoff", "handoff_short", "recap_text"),
    ),
    "agent_memories": RecordTable("id", "agent_id", "created_at", ("content",)),
    "memory_diffs": RecordTable("id", "agent_id", "created_at", ("added_text", "deleted_text")),
    "chat_messages": RecordTable("id", "agent_speaker_id", "created_at", ("content",)),
    "claude_code_messages": RecordTable(
        "id", "agent_id", "created_at", ("thinking", "text", "tool_result_text", "tool_calls_json")
    ),
    "village_goals": RecordTable("id", None, "start_time", ("goal",)),
    "agent_goals": RecordTable(
        "id", "agent_id", "start_time", ("name", "short_name", "description")
    ),
    "scaffold_events": RecordTable("id", None, "occurred_at", ("summary", "text")),
}  # fmt: skip


@dataclass(frozen=True)
class Record:
    table: str
    record_id: str
    owner: str | None
    at: datetime | None
    fields: dict[str, str]  # non-empty quotable fields only


class UnknownTable(ValueError):
    pass


def fetch_record(con: duckdb.DuckDBPyConnection, table: str, record_id: str) -> Record | None:
    """The record, or None if no row has that id. Raises UnknownTable for uncitable tables."""
    spec = RECORD_TABLES.get(table)
    if spec is None:
        raise UnknownTable(f"{table!r} is not citable; use one of {sorted(RECORD_TABLES)}")
    owner = spec.owner or "NULL"
    cols = ", ".join(spec.text)
    row = con.execute(
        f"SELECT {owner}, {spec.time}, {cols} FROM {table} WHERE {spec.key} = ? LIMIT 1",
        [record_id],
    ).fetchone()
    if row is None:
        return None
    fields = {c: v for c, v in zip(spec.text, row[2:], strict=True) if v}
    return Record(table, record_id, row[0], row[1], fields)


def record_times(
    con: duckdb.DuckDBPyConnection, refs: Iterable[tuple[str, str]]
) -> dict[tuple[str, str], datetime | None]:
    """(table, id) -> the record's time, one query per table; ids with no row are absent."""
    by_table: dict[str, set[str]] = {}
    for table, rid in refs:
        by_table.setdefault(table, set()).add(rid)
    out: dict[tuple[str, str], datetime | None] = {}
    for table, ids in by_table.items():
        spec = RECORD_TABLES.get(table)
        if spec is None:
            raise UnknownTable(f"{table!r} is not citable; use one of {sorted(RECORD_TABLES)}")
        rows = con.execute(
            f"SELECT {spec.key}, min({spec.time}) FROM {table} "
            f"WHERE {spec.key} IN (SELECT unnest(?)) GROUP BY {spec.key}",
            [sorted(ids)],
        ).fetchall()
        out.update({(table, str(k)): at for k, at in rows})
    return out


_QUOTE_CHARS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-"})
_SPACE = re.compile(r"\s+")


def norm_text(text: str) -> str:
    """Normalisation for quote matching: NFKC, straight quotes and dashes, collapsed
    whitespace, case-folded. Nothing else is forgiven (no ellipses, no paraphrase)."""
    text = unicodedata.normalize("NFKC", text).translate(_QUOTE_CHARS)
    return _SPACE.sub(" ", text).strip().casefold()


def quote_field(record: Record, quote: str) -> str | None:
    """The first field that contains `quote` after normalisation, else None."""
    q = norm_text(quote)
    for name, value in record.fields.items():
        if q in norm_text(value):
            return name
    return None


def locate(text: str, quote: str) -> tuple[int, int] | None:
    """Span of `quote` in `text` for display, matching like `norm_text` except NFKC (kept
    out so offsets map back to the original). None if not found that way."""
    chars, index = [], []
    prev_space = True
    for i, ch in enumerate(text.translate(_QUOTE_CHARS)):
        if ch.isspace():
            if prev_space:
                continue
            ch, prev_space = " ", True
        else:
            prev_space = False
        chars.append(ch.lower())
        index.append(i)
    hay = "".join(chars)
    needle = _SPACE.sub(" ", quote.translate(_QUOTE_CHARS)).strip().lower()
    pos = hay.find(needle) if needle else -1
    if pos < 0:
        return None
    return index[pos], index[pos + len(needle) - 1] + 1
