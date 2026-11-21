from datetime import date

from conftest import rows
from village_fixture import DAY_1, DAY_2, M1, S1, S2, S3, S4, A, B


def test_activity_days_union_of_sources(con):
    days = {(r["agent_id"], r["day_pt"]): r for r in rows(con, "SELECT * FROM activity_days")}
    assert set(days) == {(A, DAY_1), (A, DAY_2), (B, DAY_1), (B, date(2026, 3, 4)), (B, DAY_2)}

    a1 = days[(A, DAY_1)]
    assert (a1["n_sessions"], a1["n_turns"], a1["n_chat_messages"]) == (1, 2, 1)
    assert (a1["n_events"], a1["n_memory_updates"], a1["n_cc_messages"]) == (3, 1, 0)
    assert a1["session_ids"] == [S1] and a1["memory_ids"] == [M1]
    assert a1["event_ids"] == ["ev-start-1", "ev-talk-1", "ev-stop"]

    assert days[(A, DAY_2)]["session_ids"] == [S2, S3]
    assert days[(B, DAY_1)]["session_ids"] == [S4]
    cc_only = days[(B, date(2026, 3, 4))]
    assert cc_only["n_cc_messages"] == 1 and cc_only["cc_session_ids"] == ["sdk-1"]
    assert cc_only["first_activity_at"] == cc_only["last_activity_at"]  # nulls ignored


def test_activity_bounds_span_all_sources(con):
    ((first, last),) = con.execute(
        "SELECT first_activity_at, last_activity_at FROM activity_days WHERE agent_id = ? AND day_pt = ?",
        [A, DAY_1],
    ).fetchall()
    assert (first.hour, first.minute) == (18, 0)  # session start
    assert (last.hour, last.minute, last.second) == (18, 10, 0)  # STOP event
