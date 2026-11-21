import json

import pytest
from conftest import rows
from village_fixture import CONSOLIDATE, HANDOFF, M1, M2, S1, S2, S3, S4, STOP


@pytest.fixture(scope="module")
def sessions(con):
    return {r["session_id"]: r for r in rows(con, "SELECT * FROM sessions_enriched")}


def test_chain_links(sessions):
    assert [sessions[s]["session_index"] for s in (S1, S2, S3)] == [0, 1, 2]
    assert (sessions[S1]["prev_session_id"], sessions[S1]["next_session_id"]) == (None, S2)
    assert (sessions[S3]["prev_session_id"], sessions[S3]["next_session_id"]) == (S2, None)
    assert sessions[S4]["prev_session_id"] is None  # chains are per agent


def test_stop_regime_matches_stop_without_session_id(sessions):
    s1 = sessions[S1]
    assert (s1["regime"], s1["closing_event_id"], s1["closing_event_type"]) == (
        "stop_summary",
        STOP,
        "STOP_USING_COMPUTER",
    )
    assert s1["stop_summary"].startswith("I drafted essay one")
    assert (s1["recap_memory_id"], s1["recap_text"]) == (M1, "# Notes\n- essay one drafted")


def test_consolidate_regime_and_handoff_chain(sessions):
    s2, s3 = sessions[S2], sessions[S3]
    assert (s2["regime"], s2["closing_event_id"], s2["handoff"]) == (
        "consolidate",
        CONSOLIDATE,
        HANDOFF,
    )
    assert (s2["recap_memory_id"], s2["recap_text"]) == (M2, "- 3 subscribers")
    assert s2["goal_is_prev_handoff"] is None  # S1 has no handoff
    assert s3["goal_is_prev_handoff"] is True
    assert s3["regime"] == "unclosed" and s3["recap_memory_id"] is None


def test_turn_summary(sessions):
    s1 = sessions[S1]
    assert json.loads(s1["tool_counts_json"]) == {"bash": 1, "send_message_back_to_chat": 1}
    assert (s1["n_thinking_turns"], s1["n_chat_sends"]) == (1, 1)
    assert s1["first_turn_at"] < s1["last_turn_at"]
    s4 = sessions[S4]
    assert (s4["tool_counts_json"], s4["n_thinking_turns"], s4["first_turn_at"]) == ("{}", 0, None)


def test_session_memory_ids(sessions):
    assert sessions[S1]["memory_ids"] == [M1] and sessions[S2]["memory_ids"] == [M2]
    assert sessions[S3]["memory_ids"] == [] and sessions[S2]["recap_kind"] == "append"
