"""`memory_diffs`: lines added and deleted between each agent's consecutive memory snapshots.

The diff is a line multiset diff: a line counts as added once for each extra copy in the
new snapshot, and as deleted once for each copy that disappeared. Moved lines are not
reported. Trailing whitespace is ignored and blank lines are skipped. Added lines keep
their order in the new snapshot, deleted lines their order in the old one.

`kind` tags each diff: `initial` (the agent's first snapshot, diffed against empty),
`rewrite` (more than `REWRITE_MIN_DELETED` lines deleted: the memory-shortening step
rewrote the whole memory), or `append` (everything else).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

S, LS, TS, I64, D = pa.string(), pa.large_string(), pa.timestamp("us"), pa.int64(), pa.date32()
SCHEMA = pa.schema(
    [
        ("id", S), ("agent_id", S), ("created_at", TS), ("day_pt", D), ("prev_memory_id", S),
        ("content_chars", I64), ("prev_content_chars", I64), ("n_added", I64),
        ("n_deleted", I64), ("kind", S), ("added_text", LS), ("deleted_text", LS),
    ]
)  # fmt: skip
SOURCE_COLUMNS = ["id", "agent_id", "created_at", "day_pt", "content"]
READ_BATCH_ROWS = 256
WRITE_BATCH_ROWS = 2_000
REWRITE_MIN_DELETED = 50  # appends delete a few stale lines; shortening rewrites delete hundreds


@dataclass(frozen=True)
class LineDiff:
    added: list[str]
    deleted: list[str]


def memory_lines(content: str | None) -> list[str]:
    return [line for line in (raw.rstrip() for raw in (content or "").splitlines()) if line]


def _surplus(lines: list[str], budget: Counter[str]) -> list[str]:
    """Lines of `lines` beyond the copies counted in `budget` (consumed), in order."""
    out = []
    for line in lines:
        if budget[line] > 0:
            budget[line] -= 1
        else:
            out.append(line)
    return out


def diff_lines(old: list[str], new: list[str]) -> LineDiff:
    return LineDiff(added=_surplus(new, Counter(old)), deleted=_surplus(old, Counter(new)))


def diff_kind(is_first: bool, n_deleted: int) -> str:
    if is_first:
        return "initial"
    return "rewrite" if n_deleted > REWRITE_MIN_DELETED else "append"


def _snapshots(source: Path) -> Iterator[dict]:
    """Memory rows in file order (agent_id, created_at, id)."""
    for batch in pq.ParquetFile(source).iter_batches(READ_BATCH_ROWS, columns=SOURCE_COLUMNS):
        yield from batch.to_pylist()


def diff_rows(snapshots: Iterator[dict]) -> Iterator[dict]:
    """One output row per snapshot; the first snapshot of each agent diffs against empty."""
    prev_agent: str | None = None
    prev_id: str | None = None
    prev_lines: list[str] = []
    prev_chars: int | None = None
    for snap in snapshots:
        if snap["agent_id"] != prev_agent:
            prev_agent, prev_id, prev_lines, prev_chars = snap["agent_id"], None, [], None
        lines = memory_lines(snap["content"])
        diff = diff_lines(prev_lines, lines)
        chars = len(snap["content"] or "")
        yield {
            "id": snap["id"], "agent_id": snap["agent_id"], "created_at": snap["created_at"],
            "day_pt": snap["day_pt"], "prev_memory_id": prev_id, "content_chars": chars,
            "prev_content_chars": prev_chars, "n_added": len(diff.added),
            "n_deleted": len(diff.deleted),
            "kind": diff_kind(prev_id is None, len(diff.deleted)),
            "added_text": "\n".join(diff.added), "deleted_text": "\n".join(diff.deleted),
        }  # fmt: skip
        prev_id, prev_lines, prev_chars = snap["id"], lines, chars


def build(source: Path, out: Path) -> None:
    """Stream `agent_memories.parquet` (already sorted) into `out`; output keeps its order."""
    tmp = out.with_name(out.name + ".tmp")
    buffer: list[dict] = []
    with pq.ParquetWriter(tmp, SCHEMA, compression="zstd") as writer:
        for row in diff_rows(_snapshots(source)):
            buffer.append(row)
            if len(buffer) >= WRITE_BATCH_ROWS:
                writer.write_table(pa.Table.from_pylist(buffer, SCHEMA))
                buffer = []
        if buffer:
            writer.write_table(pa.Table.from_pylist(buffer, SCHEMA))
    tmp.replace(out)
