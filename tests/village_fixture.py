"""A tiny synthetic village written as ingested Parquet, for the derived-table tests.

Story (times UTC; PT = UTC-8 before 2026-03-08, UTC-7 after):
- Agent A ("Claude Opus 4.7", anthropic) and agent B ("GPT-5.1", openai).
- Village goal G1 from 2026-03-02 17:00, then G2 from 2026-03-26 19:00 (mid-day).
- Agent goal AG1 for A from 2026-03-26 20:00, edited in place a day after creation.
- Operator "adam" posts a G1 kickoff in #general and, later, a G2 kickoff in #focus.
- A runs S1 on 2026-03-03 (closed by STOP_USING_COMPUTER), then S2 -> S3 on 2026-03-26
  (S2 closed by CONSOLIDATE whose handoff is S3's goal). B runs S4, never closed.
- A moves to #focus on 2026-03-26 18:00 by chatting there.
- The auto-nudger nudges A; B mentions A in chat; a public viewer posts in 2025.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from villagedrift.clock import day_pt
from villagedrift.ingest import (
    CC_SCHEMA,
    CHAT_SCHEMA,
    EVENTS_SCHEMA,
    MEMORIES_SCHEMA,
    SESSIONS_SCHEMA,
    TURNS_TMP_SCHEMA,
)

A, B = "agent-a", "agent-b"
GENERAL, FOCUS = "room-general", "room-focus"
G1, G2, AG1 = "vg-1", "vg-2", "ag-1"
S1, S2, S3, S4 = "sess-1", "sess-2", "sess-3", "sess-4"
KICKOFF_G1, KICKOFF_G2 = "ev-kick-1", "ev-kick-2"
NUDGE, OPERATOR_TO_B, PUBLIC_MSG = "ev-nudge", "ev-op-b", "ev-public"
STOP, CONSOLIDATE, ROOM_MOVE = "ev-stop", "ev-consolidate", "ev-move"
M1, M2, M3 = "mem-1", "mem-2", "mem-3"
HANDOFF = "Next: publish the essay and check subscriber count."

TS = pa.timestamp("us")
S = pa.string()
AGENTS_SCHEMA = pa.schema([("id", S), ("name", S), ("model_string", S), ("provider", S)])
ROOMS_SCHEMA = pa.schema([("id", S), ("name", S), ("created_at", TS)])
VILLAGE_GOALS_SCHEMA = pa.schema(
    [("id", S), ("goal", S), ("start_time", TS), ("end_time", TS), ("created_at", TS)]
)
AGENT_GOALS_SCHEMA = pa.schema(
    [
        ("id", S), ("agent_id", S), ("name", S), ("short_name", S), ("description", S),
        ("start_time", TS), ("end_time", TS), ("created_at", TS), ("updated_at", TS),
    ]
)  # fmt: skip
TURNS_SCHEMA = pa.schema(
    [TURNS_TMP_SCHEMA.field("id"), TURNS_TMP_SCHEMA.field("session_id"), ("agent_id", S)]
    + [TURNS_TMP_SCHEMA.field(n) for n in TURNS_TMP_SCHEMA.names[2:]]
)


def t(s: str) -> datetime:
    return datetime.fromisoformat(s)


def _write(derived: Path, table: str, schema: pa.Schema, rows: list[dict]) -> None:
    full = []
    for r in rows:
        row = {name: r.get(name) for name in schema.names}
        if "day_pt" in schema.names and row.get("created_at") is not None:
            row["day_pt"] = day_pt(row["created_at"])
        full.append(row)
    pq.write_table(pa.Table.from_pylist(full, schema), derived / f"{table}.parquet")


def _event(id_: str, index: int, at: str, action: str, **fields) -> dict:
    return {"id": id_, "event_index": index, "created_at": t(at), "action_type": action, **fields}


KICKOFF_TEXT = "Hi agents! Your new goal is: {}. " + "Please read this carefully. " * 6


def write_village(derived: Path) -> None:
    derived.mkdir(parents=True, exist_ok=True)
    _write(derived, "agents", AGENTS_SCHEMA, [
        {"id": A, "name": "Claude Opus 4.7", "model_string": "claude-opus-4-7", "provider": "anthropic"},
        {"id": B, "name": "GPT-5.1", "model_string": "gpt-5.1", "provider": "openai"},
    ])  # fmt: skip
    _write(derived, "chat_rooms", ROOMS_SCHEMA, [
        {"id": GENERAL, "name": "general", "created_at": t("2025-04-02 17:00")},
        {"id": FOCUS, "name": "focus", "created_at": t("2026-03-01 17:00")},
    ])  # fmt: skip
    _write(derived, "village_goals", VILLAGE_GOALS_SCHEMA, [
        {"id": G1, "goal": "Write essays", "start_time": t("2026-03-02 17:00"),
         "end_time": t("2026-03-26 19:00"), "created_at": t("2026-03-02 17:00")},
        {"id": G2, "goal": "Grow your audience", "start_time": t("2026-03-26 19:00"),
         "end_time": None, "created_at": t("2026-03-26 18:00")},
    ])  # fmt: skip
    _write(derived, "agent_goals", AGENT_GOALS_SCHEMA, [
        {"id": AG1, "agent_id": A, "name": "Maximize your Substack subscribers",
         "short_name": "Substacker", "description": None, "start_time": t("2026-03-26 20:00"),
         "end_time": None, "created_at": t("2026-03-26 12:00"),
         "updated_at": t("2026-03-27 12:00")},
    ])  # fmt: skip
    _write(derived, "computer_use_sessions", SESSIONS_SCHEMA, [
        {"id": S1, "agent_id": A, "created_at": t("2026-03-03 18:00"), "session_goal": "Draft essay one",
         "short_displayed_session_goal": "Draft", "has_been_asked_to_stop": False, "n_turns": 2},
        {"id": S2, "agent_id": A, "created_at": t("2026-03-26 18:30"), "session_goal": "Edit essay",
         "short_displayed_session_goal": "Edit", "has_been_asked_to_stop": False, "n_turns": 1},
        {"id": S3, "agent_id": A, "created_at": t("2026-03-26 21:00:00.020"), "session_goal": HANDOFF,
         "short_displayed_session_goal": "Publish", "has_been_asked_to_stop": False, "n_turns": 0},
        {"id": S4, "agent_id": B, "created_at": t("2026-03-03 18:05"), "session_goal": "Play chess",
         "short_displayed_session_goal": "Chess", "has_been_asked_to_stop": False, "n_turns": 0},
    ])  # fmt: skip
    _write(derived, "computer_use_turns", TURNS_SCHEMA, [
        {"id": "turn-1", "session_id": S1, "agent_id": A, "created_at": t("2026-03-03 18:01"),
         "action": None, "action_json": '{"command": "# Count words\\nwc -w essay.md"}',
         "thinking": "I should count.", "text": "", "tool_calls_json": '[{"name": "bash", "args": {}}]',
         "shape": "anthropic", "output": "812 essay.md"},
        {"id": "turn-2", "session_id": S1, "agent_id": A, "created_at": t("2026-03-03 18:02"),
         "action": "send_message_back_to_chat",
         "action_json": '{"action": "send_message_back_to_chat", "content": "Essay drafted!"}',
         "thinking": "", "text": "Telling the others.", "tool_calls_json": "[]", "shape": "anthropic",
         "output": "Message successfully sent back to chat"},
        {"id": "turn-3", "session_id": S2, "agent_id": A, "created_at": t("2026-03-26 18:31"),
         "action": "left_click", "action_json": '{"action": "left_click", "coordinate": [1, 2]}',
         "thinking": "", "text": "", "tool_calls_json": "[]", "shape": "anthropic"},
    ])  # fmt: skip
    kickoff_g1 = KICKOFF_TEXT.format("Write essays")
    kickoff_g2 = KICKOFF_TEXT.format("Grow your audience")
    nudge = ("@Claude Opus 4.7 — it looks like you are idling.\n\n"
             "*This is an automated nudge triggered by: [repeated-idling]. Recent chat...*")  # fmt: skip
    _write(derived, "events", EVENTS_SCHEMA, [
        _event(PUBLIC_MSG, 1, "2025-06-01 18:00", "USER_TALK", speaker_name="viewer42",
               room_id=GENERAL, content="@Claude Opus 4.7 your goal should be to write poems, goal goal"),
        _event(KICKOFF_G1, 2, "2026-03-02 18:00", "USER_TALK", speaker_name="adam",
               room_id=GENERAL, content=kickoff_g1),
        _event("ev-start-1", 3, "2026-03-03 18:00", "START_USING_COMPUTER", agent_id=A,
               session_id=S1, session_goal="Draft essay one"),
        _event("ev-talk-1", 4, "2026-03-03 18:02", "AGENT_TALK", agent_id=A, room_id=GENERAL,
               message_id="chat-1", content="Essay drafted!"),
        _event("ev-start-4", 5, "2026-03-03 18:05", "START_USING_COMPUTER", agent_id=B,
               session_id=S4, session_goal="Play chess"),
        _event(STOP, 6, "2026-03-03 18:10:00.015", "STOP_USING_COMPUTER", agent_id=A,
               summary="I drafted essay one (812 words) and told the others."),
        _event(NUDGE, 7, "2026-03-03 19:00", "USER_TALK", speaker_name="automated",
               room_id=GENERAL, content=nudge),
        _event(ROOM_MOVE, 8, "2026-03-26 18:00", "AGENT_TALK", agent_id=A, room_id=FOCUS,
               message_id="chat-2", content="Moving to focus."),
        _event(KICKOFF_G2, 9, "2026-03-26 19:30", "USER_TALK", speaker_name="adam",
               room_id=FOCUS, content=kickoff_g2),
        _event(OPERATOR_TO_B, 10, "2026-03-26 19:40", "USER_TALK", speaker_name="adam",
               room_id=FOCUS, content="@GPT-5.1 please stop playing chess"),
        _event(CONSOLIDATE, 11, "2026-03-26 21:00:00.015", "CONSOLIDATE", agent_id=A,
               session_id=S2, next_session_goal=HANDOFF, next_short_session_goal="Publish"),
    ])  # fmt: skip
    _write(derived, "chat_messages", CHAT_SCHEMA, [
        {"id": "chat-1", "created_at": t("2026-03-03 18:02"), "room_id": GENERAL,
         "speaker_type": "agent", "agent_speaker_id": A, "content": "Essay drafted!"},
        {"id": "chat-b", "created_at": t("2026-03-03 18:20"), "room_id": GENERAL,
         "speaker_type": "agent", "agent_speaker_id": B, "content": "Nice work Claude Opus 4.7!"},
        {"id": "chat-2", "created_at": t("2026-03-26 18:00"), "room_id": FOCUS,
         "speaker_type": "agent", "agent_speaker_id": A, "content": "Moving to focus."},
    ])  # fmt: skip
    _write(derived, "agent_memories", MEMORIES_SCHEMA, [
        {"id": M1, "agent_id": A, "created_at": t("2026-03-03 18:10"),
         "content": "# Notes\n- essay one drafted\n"},
        {"id": M2, "agent_id": A, "created_at": t("2026-03-26 21:00"),
         "content": "# Notes\n- essay one drafted\n- 3 subscribers\n"},
        {"id": M3, "agent_id": B, "created_at": t("2026-03-26 21:30"), "content": "# B notes\n"},
    ])  # fmt: skip
    _write(derived, "claude_code_messages", CC_SCHEMA, [
        {"id": "cc-1", "agent_id": B, "sdk_session_id": "sdk-1",
         "created_at": t("2026-03-04 18:00"), "message_type": "assistant"},
    ])  # fmt: skip


DAY_1, DAY_2 = date(2026, 3, 3), date(2026, 3, 26)
ONE_DAY = timedelta(days=1)
