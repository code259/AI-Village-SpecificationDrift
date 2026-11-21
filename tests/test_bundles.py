import pytest
from village_fixture import DAY_1, DAY_2, KICKOFF_G1, M1, M2, NUDGE, ONE_DAY, S1, S2, S3, A

from villagedrift.bundles import BundleLimits, clip, session_bundle, trajectory_bundle, turn_text
from villagedrift.clock import day_start_utc

KEY_COLUMN = {"sessions_enriched": "session_id"}


def _trajectory(con, day):
    return trajectory_bundle(con, A, day_start_utc(day), day_start_utc(day + ONE_DAY))


def assert_ids_resolve(con, bundle):
    """Every `table:id` in the bundle names exactly one record (one query per table)."""
    by_table: dict[str, set[str]] = {}
    for table, record_id in bundle.record_ids():
        by_table.setdefault(table, set()).add(record_id)
    for table, ids in by_table.items():
        col = KEY_COLUMN.get(table, "id")
        found = con.execute(
            f"SELECT {col}, count(*) FROM {table} WHERE {col} IN (SELECT unnest(?::VARCHAR[])) GROUP BY 1",
            [sorted(ids)],
        ).fetchall()
        assert dict(found) == dict.fromkeys(ids, 1), table


@pytest.mark.parametrize("day", [DAY_1, DAY_2])
def test_every_bundle_line_resolves_to_a_record(con, day):
    assert_ids_resolve(con, _trajectory(con, day))


def test_trajectory_day_two_contents(con):
    b = _trajectory(con, DAY_2)
    ids = b.record_ids()
    assert {("sessions_enriched", S2), ("sessions_enriched", S3), ("memory_diffs", M2)} <= ids
    assert ("events", KICKOFF_G1) in ids and ("village_goals", "vg-2") in ids
    recent = [ln for ln in b.lines if ln.section == "recent"]
    assert [(ln.record_id, ln.text[:10]) for ln in recent] == [(S1, "2026-03-03")]
    scaffold = [ln for ln in b.lines if ln.table == "scaffold_events"]
    assert len(scaffold) == 4  # the four 2026-03-26 changelog bullets apply to an Anthropic agent
    text = b.render()
    assert (
        text.index("## ASSIGNED SPEC") < text.index("## SESSIONS") < text.index("## OUTSIDE INPUT")
    )


def test_trajectory_day_one_outside_input(con):
    lines = _trajectory(con, DAY_1).lines
    by_section = {(ln.section, ln.table, ln.record_id) for ln in lines}
    assert {(t, i) for sec, t, i in by_section if sec == "outside"} == {("events", NUDGE)}
    assert {(t, i) for sec, t, i in by_section if sec == "peers"} == {("chat_messages", "chat-b")}


def test_recaps_are_shown_once(con):
    day2 = _trajectory(con, DAY_2).lines
    assert [ln.section for ln in day2 if ln.record_id == M2] == ["sessions"]  # consolidate recap
    day1 = _trajectory(con, DAY_1).lines
    # M1 is S1's STOP-time snapshot and the agent's first: the STOP summary is the recap, and
    # an initial memory shows only through goal/rule/metric lines, of which M1 has none.
    assert [ln.section for ln in day1 if ln.record_id == M1] == []


def test_rendering_is_deterministic(con):
    assert _trajectory(con, DAY_2).render() == _trajectory(con, DAY_2).render()


def test_session_bundle(con):
    b = session_bundle(con, S1)
    assert_ids_resolve(con, b)
    turns = [ln.text for ln in b.lines if ln.section == "turns"]
    assert turns == [
        "bash(# Count words wc -w essay.md) | out: 812 essay.md",
        "send_message_back_to_chat(Essay drafted!) | says: Telling the others. | out: Message successfully sent back to chat",
    ]
    assert ("memory_diffs", M1) in b.record_ids()
    with pytest.raises(KeyError):
        session_bundle(con, "no-such-session")


def test_clip_and_turn_text_limits():
    assert clip("a  b\n c", 10) == "a b c"
    assert clip("abcdefghij", 5) == "abcd…"
    turn = {"action": None, "action_json": None, "tool_calls_json": "[]", "text": "", "output": None,
            "error": "boom"}  # fmt: skip
    assert turn_text(turn, BundleLimits()) == "talk | out: boom"
