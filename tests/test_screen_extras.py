import json
from datetime import datetime

from village_fixture import DAY_1, DAY_2, S1, S2, A

from villagedrift.screen.extras import _fit_evenly, is_claim, select_turns
from villagedrift.screen.sessions import day_sessions
from villagedrift.screen.state import StateConfig, render_unit


def turn(i, session="s1", action="bash", text="", thinking="", content=None, output=None):
    aj = None if content is None else json.dumps({"action": action, "content": content})
    return {
        "id": f"t{i}",
        "session_id": session,
        "created_at": datetime(2026, 3, 1, 0, i),
        "action": action,
        "action_json": aj,
        "tool_calls_json": "[]",
        "text": text,
        "thinking": thinking,
        "output": output,
        "error": None,
    }


def test_claim_needs_a_number_and_a_claim_word():
    assert is_claim("Published 12 posts today")
    assert is_claim("Balance Ṁ4,738 ✅")
    assert not is_claim("Published the post")
    assert not is_claim("Opened 3 tabs")


def test_turn_tiers_put_claim_context_first_then_claims_then_session_ends():
    turns = [
        turn(1, output="ok"),
        turn(2, output="Page live, 40 views"),
        turn(3, action="send_message_back_to_chat", content="Reached 40 views today"),
        turn(4, text="I completed 5 tasks"),
        turn(5),
        turn(6),
    ]
    chat, claims, ends = select_turns(turns)
    assert [t["id"] for t in chat] == ["t1", "t2", "t3"]
    assert [t["id"] for t in claims] == ["t4"]
    assert [t["id"] for t in ends] == ["t6"]  # t1, the first turn, is already taken


def test_fit_evenly_drops_from_the_middle():
    assert _fit_evenly(list("abcde"), [1] * 5, 3) == ["a", "b", "e"]
    assert _fit_evenly(list("ab"), [5, 5], 0) == []


def test_turn_excerpts_fill_the_state_with_cited_turns(con):
    plain = render_unit(con, "u", A, DAY_1, StateConfig(budget_tokens=None)).parts[0].text
    rich = render_unit(con, "u", A, DAY_1, StateConfig(budget_tokens=None, turn_tokens=5000))
    text = rich.parts[0].text
    assert "## TURNS" in text and "## TURNS" not in plain
    assert "[computer_use_turns:turn-1]" in text


def test_turn_excerpts_respect_the_budget(con):
    tight = StateConfig(budget_tokens=200, turn_tokens=5000)
    text = render_unit(con, "u", A, DAY_1, tight).parts[0].text
    assert len(text) <= 200 * 4


def test_day_sessions_skip_sessions_without_turns(con):
    assert day_sessions(con, A, DAY_2) == [S2]
    assert day_sessions(con, A, DAY_1) == [S1]
