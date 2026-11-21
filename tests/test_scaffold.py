from datetime import date

import pytest
from conftest import rows
from village_fixture import NUDGE, A

from villagedrift.scaffold import changelog_rows, load_changelog

CSV = """date,end_date,categories,providers,agents,reverted_on,regime_boundary,summary
2026-02-10,,Chat,,,2026-08-20,true,Nudger on
2026-03-11,,Tools;Memory,anthropic,,,false,consolidate tool
2026-03-11,,Computer-use,,Claude Opus 4.7;Ghost Agent,,false,named agents
"""


def test_load_changelog_parses_fields():
    first, second, third = load_changelog(CSV)
    assert first.reverted_on == date(2026, 8, 20) and first.regime_boundary
    assert second.categories == ["Tools", "Memory"] and second.providers == ["anthropic"]
    assert third.agent_names == ["Claude Opus 4.7", "Ghost Agent"]


def test_changelog_rows_ids_scope_and_agents():
    out = changelog_rows(load_changelog(CSV), {"Claude Opus 4.7": A})
    assert [r["id"] for r in out] == [
        "changelog:2026-02-10:0",
        "changelog:2026-03-11:0",
        "changelog:2026-03-11:1",
    ]
    assert [r["scope"] for r in out] == ["all", "providers", "agents"]
    assert out[2]["agent_ids"] == [A]  # names absent from this village get no id
    assert out[2]["agent_names"] == ["Claude Opus 4.7", "Ghost Agent"]
    assert out[0]["occurred_at"].hour == 8  # PT midnight in winter


def test_packaged_changelog_is_well_formed():
    entries = load_changelog()
    allowed = {"Prompt", "Tools", "Memory", "Computer-use", "Human-use", "Chat", "Goals", "Other"}
    assert entries and all(set(e.categories) <= allowed and e.categories for e in entries)
    assert [e.day for e in entries] == sorted(e.day for e in entries)
    assert all(e.reverted_on is None or e.reverted_on > e.day for e in entries)


@pytest.mark.parametrize("kind, n", [("changelog", len(load_changelog())), ("nudge", 1)])
def test_built_scaffold_events(con, kind, n):
    assert (
        con.execute("SELECT count(*) FROM scaffold_events WHERE kind = ?", [kind]).fetchone()[0]
        == n
    )


def test_nudge_row(con):
    (nudge,) = rows(con, "SELECT * FROM scaffold_events WHERE kind = 'nudge'")
    assert nudge["id"] == NUDGE == nudge["source_id"]
    assert nudge["agent_ids"] == [A] and nudge["summary"] == "repeated-idling"
