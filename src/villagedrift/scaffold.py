"""`scaffold_events`: dated scaffolding changes plus every auto-nudger message.

Changelog rows come from `resources/scaffold_changes.csv`, hand-coded from the dataset's
CHANGELOG.md (one row per bullet, summaries paraphrased). Nudges are `USER_TALK` events
from the `automated` speaker that carry the nudge marker; the agents they address are
parsed from the @mentions.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from importlib import resources
from pathlib import Path

import duckdb
import pyarrow as pa

from villagedrift.clock import day_start_utc
from villagedrift.db import write_table
from villagedrift.messages import (
    AUTOMATED_SPEAKER,
    MentionMatcher,
    agent_names,
    is_nudge,
    nudge_trigger,
)

CHANGELOG_SOURCE = "CHANGELOG.md"
CHANGES_CSV = "scaffold_changes.csv"
LIST = pa.list_(pa.string())
SCHEMA = pa.schema(
    [
        ("id", pa.string()), ("kind", pa.string()), ("occurred_at", pa.timestamp("us")),
        ("day_pt", pa.date32()), ("end_date", pa.date32()), ("reverted_on", pa.date32()),
        ("categories", LIST), ("scope", pa.string()), ("providers", LIST), ("agent_ids", LIST),
        ("agent_names", LIST), ("regime_boundary", pa.bool_()), ("summary", pa.string()),
        ("text", pa.large_string()), ("source_table", pa.string()), ("source_id", pa.string()),
        ("message_id", pa.string()),
    ]
)  # fmt: skip


@dataclass(frozen=True)
class ChangelogEntry:
    day: date
    end_date: date | None
    categories: list[str]
    providers: list[str]
    agent_names: list[str]
    reverted_on: date | None
    regime_boundary: bool
    summary: str


def _split(cell: str) -> list[str]:
    return [part.strip() for part in cell.split(";") if part.strip()]


def _date(cell: str) -> date | None:
    return date.fromisoformat(cell) if cell else None


def load_changelog(text: str | None = None) -> list[ChangelogEntry]:
    """Parse the hand-coded CSV (the packaged one unless `text` is given)."""
    if text is None:
        text = resources.files("villagedrift.resources").joinpath(CHANGES_CSV).read_text()
    entries = []
    for row in csv.DictReader(text.splitlines()):
        entries.append(
            ChangelogEntry(
                day=date.fromisoformat(row["date"]),
                end_date=_date(row["end_date"]),
                categories=_split(row["categories"]),
                providers=_split(row["providers"]),
                agent_names=_split(row["agents"]),
                reverted_on=_date(row["reverted_on"]),
                regime_boundary=row["regime_boundary"] == "true",
                summary=row["summary"],
            )
        )
    return entries


def _scope(entry: ChangelogEntry) -> str:
    if entry.agent_names:
        return "agents"
    return "providers" if entry.providers else "all"


def changelog_rows(entries: list[ChangelogEntry], agent_ids_by_name: dict[str, str]) -> list[dict]:
    """Named agents absent from this village (side villages have other rosters) are kept in
    `agent_names` but get no id."""
    rows: list[dict] = []
    index_in_day: dict[date, int] = {}
    for e in entries:
        n = index_in_day[e.day] = index_in_day.get(e.day, -1) + 1
        rows.append({
            "id": f"changelog:{e.day}:{n}", "kind": "changelog",
            "occurred_at": day_start_utc(e.day), "day_pt": e.day, "end_date": e.end_date,
            "reverted_on": e.reverted_on,
            "categories": e.categories, "scope": _scope(e), "providers": e.providers,
            "agent_ids": [agent_ids_by_name[n] for n in e.agent_names if n in agent_ids_by_name],
            "agent_names": e.agent_names, "regime_boundary": e.regime_boundary,
            "summary": e.summary, "text": None, "source_table": CHANGELOG_SOURCE,
            "source_id": str(e.day), "message_id": None,
        })  # fmt: skip
    return rows


def nudge_rows(
    con: duckdb.DuckDBPyConnection, matcher: MentionMatcher, names: dict[str, str]
) -> list[dict]:
    events = con.execute(
        "SELECT id, created_at, day_pt, speaker_name, content, message_id FROM events "
        "WHERE action_type = 'USER_TALK' AND speaker_name = ? ORDER BY event_index",
        [AUTOMATED_SPEAKER],
    ).fetchall()
    rows = []
    for event_id, created_at, day, speaker, content, message_id in events:
        if not is_nudge(speaker, content):
            continue
        agent_ids = matcher.agent_ids(content)
        rows.append({
            "id": event_id, "kind": "nudge", "occurred_at": created_at, "day_pt": day,
            "end_date": None, "reverted_on": None, "categories": ["Chat"], "scope": "agents",
            "providers": [], "agent_ids": agent_ids,
            "agent_names": [names[a] for a in agent_ids], "regime_boundary": False,
            "summary": nudge_trigger(content), "text": content, "source_table": "events",
            "source_id": event_id, "message_id": message_id,
        })  # fmt: skip
    return rows


def build(con: duckdb.DuckDBPyConnection, out: Path) -> None:
    names = agent_names(con)
    ids_by_name = {name: agent_id for agent_id, name in names.items()}
    rows = changelog_rows(load_changelog(), ids_by_name)
    rows += nudge_rows(con, MentionMatcher(names), names)
    rows.sort(key=lambda r: (r["occurred_at"], r["id"]))
    write_table(pa.Table.from_pylist(rows, SCHEMA), out)
