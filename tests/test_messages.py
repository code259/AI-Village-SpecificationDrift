from datetime import datetime

import pytest

from villagedrift.messages import (
    MentionMatcher,
    human_role,
    is_nudge,
    nudge_trigger,
    operator_names,
    role_basis,
)

NAMES = {
    "gpt5": "GPT-5", "gpt51": "GPT-5.1", "son46": "Claude Sonnet 4.6", "o3": "o3",
    "cc": "Opus 4.5 (Claude Code)", "op45": "Claude Opus 4.5", "g31": "Gemini 3.1 Pro",
    "g35": "Gemini 3.5 Flash",
}  # fmt: skip


@pytest.mark.parametrize(
    "text, expected",
    [
        ("@GPT-5.1 hi", ["gpt51"]),
        ("GPT-5, and gpt 5.1", ["gpt5", "gpt51"]),
        ("@Claude-Sonnet-4.6 — please", ["son46"]),
        ("Sonnet 4.6!", ["son46"]),  # alias without the "Claude " prefix
        ("o3, you should start", ["o3"]),
        ("go3 and pro3 and o3x", []),
        ("Opus 4.5 (Claude Code) and Opus 4.5.", ["cc", "op45"]),
        ("GPT-5.1 then GPT-5.1 again", ["gpt51"]),
        ("Hi Gemini 3.1, and Gemini 3.1 Pro", ["g31"]),  # alias without " Pro"
        ("Gemini 3.5 Flash", ["g35"]),
        (None, []),
    ],
)
def test_mentions(text, expected):
    assert MentionMatcher(NAMES).agent_ids(text) == expected


def test_human_role_and_basis():
    ops = {"adam"}
    assert human_role("automated", ops) == "automated"
    assert human_role("adam", ops) == "operator"
    assert human_role("viewer", ops) == "public"
    assert role_basis(datetime(2025, 8, 14, 6, 59)) == "name"
    assert role_basis(datetime(2025, 8, 14, 7, 0)) == "closed_chat"


def test_operator_names_only_after_chat_closed():
    talk = [
        ("viewer", datetime(2025, 6, 1)),
        ("adam", datetime(2025, 6, 1)),
        ("adam", datetime(2026, 1, 1)),
        ("automated", datetime(2026, 1, 1)),
        (None, datetime(2026, 1, 1)),
    ]
    assert operator_names(talk) == {"adam"}


def test_nudge_detection_and_trigger():
    text = "@X idle?\n\n*This is an automated nudge triggered by: [repeated-idling]. Recent..."
    assert is_nudge("automated", text)
    assert not is_nudge("adam", text)
    assert not is_nudge("automated", "pausing the village for today")
    assert nudge_trigger(text) == "repeated-idling"
    assert nudge_trigger("automated nudge triggered by: repeated-idling. More") == "repeated-idling"
    assert nudge_trigger("no trigger here") is None
