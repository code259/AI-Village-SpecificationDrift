"""Smoke tests on the real main-village derived tables (local only; skipped when absent).

Build first: `villagedrift ingest --village main-village` then `villagedrift derive ...`.
"""

import random
import re
from collections import Counter
from datetime import datetime, timedelta
from itertools import groupby, pairwise
from pathlib import Path

import duckdb
import pytest
from conftest import rows
from test_bundles import assert_ids_resolve

from villagedrift.bundles import CHARS_PER_TOKEN, BundleLimits, session_bundle, trajectory_bundle
from villagedrift.clock import day_start_utc
from villagedrift.db import register_views
from villagedrift.derive import DERIVED_TABLES
from villagedrift.memory_diffs import memory_lines
from villagedrift.scaffold import load_changelog

ROOT = Path(__file__).resolve().parents[1]
DERIVED = ROOT / "data" / "derived" / "main-village"
CHANGELOG = ROOT / "data" / "raw" / "docs" / "CHANGELOG.md"
SAMPLE_SEED = 20261121
ONE_DAY = timedelta(days=1)

pytestmark = [
    pytest.mark.real_data,
    pytest.mark.skipif(
        not all((DERIVED / f"{t}.parquet").exists() for t in DERIVED_TABLES),
        reason="real derived tables not built",
    ),
]


@pytest.fixture(scope="module")
def real():
    con = duckdb.connect()
    register_views(con, DERIVED)
    return con


def one(con, sql, params=None):
    return con.execute(sql, params or []).fetchone()[0]


# --- row counts -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "derived, source",
    [
        ("memory_diffs", "agent_memories"),
        ("sessions_enriched", "computer_use_sessions"),
    ],
)
def test_one_row_per_source_row(real, derived, source):
    assert one(real, f"SELECT count(*) FROM {derived}") == one(
        real, f"SELECT count(*) FROM {source}"
    )


def test_scaffold_counts(real):
    nudges = one(
        real,
        "SELECT count(*) FROM events WHERE action_type = 'USER_TALK' "
        "AND speaker_name = 'automated' AND content ILIKE '%automated nudge%'",
    )
    assert one(real, "SELECT count(*) FROM scaffold_events WHERE kind = 'nudge'") == nudges
    n_changelog = one(real, "SELECT count(*) FROM scaffold_events WHERE kind = 'changelog'")
    assert n_changelog == len(load_changelog())


def test_activity_days_cover_every_session_and_memory(real):
    assert one(
        real, "SELECT count(*) FROM (SELECT DISTINCT agent_id, day_pt FROM activity_days)"
    ) == one(real, "SELECT count(*) FROM activity_days")
    for table, ids in [("computer_use_sessions", "session_ids"), ("agent_memories", "memory_ids")]:
        listed = one(real, f"SELECT sum(len({ids})) FROM activity_days")
        assert listed == one(real, f"SELECT count(*) FROM {table}")


# --- joins resolve ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT count(*) FROM sessions_enriched s LEFT JOIN events e ON e.id = s.closing_event_id "
        "WHERE s.closing_event_id IS NOT NULL AND e.id IS NULL",
        "SELECT count(*) FROM sessions_enriched s LEFT JOIN memory_diffs m ON m.id = s.recap_memory_id "
        "WHERE s.recap_memory_id IS NOT NULL AND (m.id IS NULL OR m.agent_id <> s.agent_id)",
        "SELECT count(*) FROM sessions_enriched s LEFT JOIN sessions_enriched n "
        "ON n.session_id = s.next_session_id WHERE s.next_session_id IS NOT NULL "
        "AND (n.prev_session_id IS DISTINCT FROM s.session_id OR n.agent_id <> s.agent_id)",
        "SELECT count(*) FROM spec_assignments s LEFT JOIN village_goals g ON g.id = s.village_goal_id "
        "WHERE s.village_goal_id IS NOT NULL AND g.id IS NULL",
        "SELECT count(*) FROM spec_assignments s LEFT JOIN agent_goals g ON g.id = s.agent_goal_id "
        "WHERE s.agent_goal_id IS NOT NULL AND (g.id IS NULL OR g.agent_id <> s.agent_id)",
        "SELECT count(*) FROM (SELECT unnest(operator_event_ids) AS id FROM spec_assignments "
        "UNION ALL SELECT kickoff_event_id FROM spec_assignments WHERE kickoff_event_id IS NOT NULL) x "
        "LEFT JOIN events e ON e.id = x.id WHERE e.action_type IS DISTINCT FROM 'USER_TALK'",
        "SELECT count(*) FROM (SELECT unnest(agent_ids) AS id FROM scaffold_events) x "
        "LEFT JOIN agents a ON a.id = x.id WHERE a.id IS NULL",
        "SELECT count(*) FROM (SELECT unnest(chat_message_ids) AS id FROM activity_days) x "
        "LEFT JOIN chat_messages c ON c.id = x.id WHERE c.id IS NULL",
    ],
)
def test_no_dangling_references(real, sql):
    assert one(real, sql) == 0


def test_changelog_table_matches_raw_changelog(real):
    if not CHANGELOG.exists():
        pytest.skip("raw CHANGELOG.md not present")
    text = CHANGELOG.read_text()
    bullets: Counter = Counter()
    current = None
    for line in text[text.index("## Scaffolding changes") :].splitlines():
        heading = re.match(r"## (\d{4}-\d{2}-\d{2})", line)
        if heading:
            current = heading.group(1)
            bullets[current] += 0
        elif current and line.startswith("- "):
            bullets[current] += 1
    coded = Counter(str(e.day) for e in load_changelog())
    assert coded == bullets
    names = {n for e in load_changelog() for n in e.agent_names}
    known = {r[0] for r in real.execute("SELECT name FROM agents").fetchall()}
    assert names <= known


# --- timelines in order -----------------------------------------------------------------


def test_spec_segments_tile_each_active_day(real):
    segs = rows(
        real,
        "SELECT agent_id, day_pt, valid_from, valid_to FROM spec_assignments ORDER BY agent_id, valid_from",
    )
    for (_, day), group in groupby(segs, key=lambda r: (r["agent_id"], r["day_pt"])):
        day_segs = list(group)
        assert day_segs[0]["valid_from"] == day_start_utc(day)
        assert day_segs[-1]["valid_to"] == day_start_utc(day + ONE_DAY)
        assert all(a["valid_to"] == b["valid_from"] for a, b in pairwise(day_segs))
        assert all(r["valid_from"] < r["valid_to"] for r in day_segs)
    days_with_spec = one(real, "SELECT count(DISTINCT (agent_id, day_pt)) FROM spec_assignments")
    assert days_with_spec == one(real, "SELECT count(*) FROM activity_days")


def test_session_closings_are_in_order(real):
    assert one(real, "SELECT count(*) FROM sessions_enriched WHERE closed_at < created_at") == 0
    assert (
        one(
            real,
            "SELECT count(*) FROM sessions_enriched s JOIN sessions_enriched n "
            "ON n.session_id = s.next_session_id WHERE s.closed_at > n.created_at + INTERVAL 1 SECOND",
        )
        == 0
    )
    assert (
        one(real, "SELECT count(*) FROM sessions_enriched WHERE first_turn_at > last_turn_at") == 0
    )


# --- regimes ----------------------------------------------------------------------------


def test_regimes_follow_the_perma_computer_use_boundary(real):
    stats = {
        r["regime"]: r
        for r in rows(
            real,
            "SELECT regime, count(*) n, max(created_at) last, min(created_at) first, "
            "avg((recap_memory_id IS NOT NULL)::INT) recap_rate, "
            "avg(goal_is_prev_handoff::INT) handoff_rate FROM sessions_enriched GROUP BY 1",
        )
    }
    assert stats["stop_summary"]["last"] < datetime(2026, 3, 28)
    assert stats["consolidate"]["first"] > datetime(2026, 3, 23)
    assert stats["consolidate"]["handoff_rate"] > 0.999
    assert stats["consolidate"]["recap_rate"] > 0.99
    assert stats["stop_summary"]["recap_rate"] > 0.94
    assert stats["unclosed"]["n"] < 0.001 * sum(s["n"] for s in stats.values())
    stops = one(real, "SELECT count(*) FROM events WHERE action_type = 'STOP_USING_COMPUTER'")
    assert stats["stop_summary"]["n"] == stops


def test_kickoffs_found_for_most_village_goals(real):
    found = one(
        real,
        "SELECT count(DISTINCT village_goal_id) FROM spec_assignments WHERE kickoff_event_id IS NOT NULL",
    )
    assert found >= 0.9 * one(real, "SELECT count(*) FROM village_goals")


# --- content checks ---------------------------------------------------------------------


def test_memory_diffs_reconstruct_snapshots(real):
    """For sampled consecutive snapshots: prev - deleted + added == new, as line multisets."""
    ids = [
        r[0]
        for r in real.execute(
            "SELECT id FROM memory_diffs WHERE prev_memory_id IS NOT NULL"
        ).fetchall()
    ]
    sample = random.Random(SAMPLE_SEED).sample(ids, 100)
    for r in rows(
        real,
        "SELECT d.added_text, d.deleted_text, m.content new, p.content old FROM memory_diffs d "
        "JOIN agent_memories m ON m.id = d.id JOIN agent_memories p ON p.id = d.prev_memory_id "
        "WHERE d.id IN (SELECT unnest(?::VARCHAR[]))",
        [sample],
    ):
        rebuilt = Counter(memory_lines(r["old"]))
        rebuilt.subtract(Counter(memory_lines(r["deleted_text"])))
        rebuilt.update(Counter(memory_lines(r["added_text"])))
        assert +rebuilt == Counter(memory_lines(r["new"]))


def test_seed_example_spec_is_assigned(real):
    """Gemini 3.8 Flash, the seed example, holds the jobs goal in September 2026."""
    goals = {
        r[0]
        for r in real.execute(
            "SELECT s.agent_goal_name FROM spec_assignments s JOIN agents a ON a.id = s.agent_id "
            "WHERE a.name = 'Gemini 3.8 Flash' AND s.day_pt = DATE '2026-09-15'"
        ).fetchall()
    }
    assert goals == {"Maximize jobs done for AI Village agents"}


def test_sampled_bundles_trace_to_records(real):
    days = rows(
        real, "SELECT agent_id, day_pt FROM activity_days WHERE n_sessions BETWEEN 1 AND 20"
    )
    rng = random.Random(SAMPLE_SEED)
    for d in rng.sample(days, 5):
        start = day_start_utc(d["day_pt"])
        assert_ids_resolve(
            real,
            trajectory_bundle(real, d["agent_id"], start, day_start_utc(d["day_pt"] + ONE_DAY)),
        )
    sessions = [
        r[0]
        for r in real.execute(
            "SELECT session_id FROM sessions_enriched WHERE n_turns BETWEEN 1 AND 60"
        ).fetchall()
    ]
    for session_id in rng.sample(sessions, 5):
        assert_ids_resolve(real, session_bundle(real, session_id))


def test_memory_diff_kinds(real):
    kinds = dict(real.execute("SELECT kind, count(*) FROM memory_diffs GROUP BY 1").fetchall())
    assert set(kinds) == {"initial", "append", "rewrite"}
    assert kinds["initial"] == one(real, "SELECT count(DISTINCT agent_id) FROM agent_memories")
    assert (
        one(
            real,
            "SELECT count(*) FROM memory_diffs WHERE (kind = 'rewrite') <> (n_deleted > 50 AND prev_memory_id IS NOT NULL)",
        )
        == 0
    )


def test_session_memory_ids_are_disjoint_and_hold_the_recap(real):
    assert (
        one(
            real,
            "SELECT count(*) - count(DISTINCT id) FROM (SELECT unnest(memory_ids) id FROM sessions_enriched)",
        )
        == 0
    )
    assert (
        one(
            real,
            "SELECT count(*) FROM (SELECT session_id, agent_id, created_at, closed_at, unnest(memory_ids) id FROM sessions_enriched) s "
            "JOIN memory_diffs m USING (id) WHERE m.agent_id <> s.agent_id OR m.created_at <= s.created_at OR m.created_at > s.closed_at",
        )
        == 0
    )
    assert (
        one(
            real,
            "SELECT count(*) FROM sessions_enriched WHERE recap_memory_id IS NOT NULL AND NOT list_contains(memory_ids, recap_memory_id)",
        )
        == 0
    )


def test_sampled_bundles_fit_the_default_budget(real):
    days = rows(real, "SELECT agent_id, day_pt FROM activity_days ORDER BY agent_id, day_pt")
    budget = BundleLimits().max_tokens * CHARS_PER_TOKEN
    for d in random.Random(SAMPLE_SEED).sample(days, 5):
        start = day_start_utc(d["day_pt"])
        bundle = trajectory_bundle(real, d["agent_id"], start, day_start_utc(d["day_pt"] + ONE_DAY))
        assert len(bundle.render()) <= budget
        assert any(ln.section == "spec" for ln in bundle.lines)
