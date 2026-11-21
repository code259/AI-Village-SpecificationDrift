from datetime import date, datetime
from itertools import pairwise

import pytest
from conftest import rows
from village_fixture import (
    AG1,
    DAY_2,
    FOCUS,
    G1,
    G2,
    GENERAL,
    KICKOFF_G1,
    KICKOFF_G2,
    OPERATOR_TO_B,
    A,
    B,
)

from villagedrift.spec import (
    OperatorMessage,
    RoomSignal,
    VillageGoal,
    Window,
    collapse_rooms,
    detect_kickoffs,
)

LONG = "Your new goal is X. " + "x" * 200


def _msg(id_, at, room, text=LONG, mentioned=()):
    return OperatorMessage(id_, at, room, text, tuple(mentioned))


def test_detect_kickoffs_first_qualifying_message_per_room():
    goal = VillageGoal("g", "X", Window(datetime(2026, 1, 5, 17), None))
    msgs = [
        _msg("too-early", datetime(2026, 1, 5, 14), "r1"),
        _msg("short", datetime(2026, 1, 5, 17, 30), "r1", text="new goal soon"),
        _msg("no-goal-word", datetime(2026, 1, 5, 17, 40), "r1", text="y" * 300),
        _msg("r1-kick", datetime(2026, 1, 5, 18), "r1"),
        _msg("r1-later", datetime(2026, 1, 5, 19), "r1"),
        _msg("r2-kick", datetime(2026, 1, 5, 16), "r2"),  # within the 2h lead
        _msg("too-late", datetime(2026, 1, 6, 18), "r3"),
    ]
    found = detect_kickoffs([goal], msgs)
    assert {k: m.event_id for k, m in found.items()} == {
        ("g", "r1"): "r1-kick",
        ("g", "r2"): "r2-kick",
    }


def test_collapse_rooms_keeps_changes_only():
    t = [datetime(2026, 1, 1, h) for h in range(4)]
    sigs = [RoomSignal(t[0], "a", "e0"), RoomSignal(t[1], "a", "e1"), RoomSignal(t[2], "b", "e2"),
            RoomSignal(t[3], "a", "e3")]  # fmt: skip
    assert [s.event_id for s in collapse_rooms(sigs)] == ["e0", "e2", "e3"]


@pytest.fixture(scope="module")
def specs(con):
    return rows(con, "SELECT * FROM spec_assignments ORDER BY agent_id, valid_from")


def test_agent_a_day_two_is_split_at_every_change(specs):
    day2 = [s for s in specs if s["agent_id"] == A and s["day_pt"] == DAY_2]
    hours = [s["valid_from"].hour for s in day2]
    assert hours == [
        7,
        18,
        19,
        19,
        20,
    ]  # PT midnight (PDT), room move, goal switch, kickoff, agent goal
    assert [s["changed"] for s in day2] == [
        [],
        ["room", "kickoff"],
        ["village_goal"],
        ["kickoff"],
        ["agent_goal"],
    ]
    assert [s["room_id"] for s in day2] == [GENERAL, FOCUS, FOCUS, FOCUS, FOCUS]
    assert [s["village_goal_id"] for s in day2] == [G1, G1, G2, G2, G2]
    assert [s["kickoff_event_id"] for s in day2] == [KICKOFF_G1, None, None, KICKOFF_G2, KICKOFF_G2]
    last = day2[-1]
    assert last["agent_goal_id"] == AG1 and last["agent_goal_edited_at"] == datetime(
        2026, 3, 27, 12
    )
    assert all(a["valid_to"] == b["valid_from"] for a, b in pairwise(day2))
    assert last["valid_to"] == datetime(2026, 3, 27, 7)


def test_first_segment_and_merged_room_signal(specs):
    first = next(s for s in specs if s["agent_id"] == A)
    assert first["changed"] == ["start"] and first["day_pt"] == date(2026, 3, 3)
    assert first["room_event_id"] is None  # default #general until the agent first speaks


def test_operator_messages_go_to_the_addressed_agent(specs):
    b_ops = [i for s in specs if s["agent_id"] == B for i in s["operator_event_ids"]]
    a_ops = [i for s in specs if s["agent_id"] == A for i in s["operator_event_ids"]]
    assert b_ops == [OPERATOR_TO_B] and a_ops == []


def test_spec_key_tracks_goals_and_kickoff(specs):
    b = [s for s in specs if s["agent_id"] == B]
    assert len({s["spec_key"] for s in b[:3]}) == 1  # same spec across days
    assert b[3]["spec_key"] != b[2]["spec_key"]
