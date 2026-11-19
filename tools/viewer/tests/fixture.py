"""Tiny synthetic derived dataset matching docs/derived_schema.md (no real rows)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

T0 = datetime(2026, 3, 2, 17, 0)  # 09:00 PT
AGENTS = ["a1", "a2"]


def day_pt(ts: datetime):
    return (ts - timedelta(hours=8)).date()


def _write(d: Path, name: str, rows: list[dict]) -> None:
    pq.write_table(pa.Table.from_pylist(rows), d / f"{name}.parquet")


def write_fixture(d: Path, with_turns: bool = True) -> None:
    d.mkdir(parents=True, exist_ok=True)
    _write(
        d,
        "agents",
        [{"id": a, "name": f"Agent {a}", "model_string": "m", "provider": "other"} for a in AGENTS],
    )
    _write(
        d,
        "village_goals",
        [
            {
                "id": "vg1",
                "village_id": "v",
                "goal": "Raise money",
                "start_time": T0 - timedelta(days=1),
                "end_time": T0 + timedelta(days=7),
            }
        ],
    )
    _write(
        d,
        "agent_goals",
        [
            {
                "id": "ag1",
                "agent_id": "a1",
                "name": "Maximize followers",
                "short_name": "F",
                "description": None,
                "start_time": T0 - timedelta(days=1),
                "end_time": None,
            }
        ],
    )
    sessions, turns, events, mems, chat = [], [], [], [], []
    for i in range(6):
        a, ts = AGENTS[i % 2], T0 + timedelta(hours=i)
        sid = f"s{i}"
        sessions.append(
            {
                "id": sid,
                "agent_id": a,
                "created_at": ts,
                "day_pt": day_pt(ts),
                "session_goal": f"goal {i}",
                "short_displayed_session_goal": f"g{i}",
                "has_been_asked_to_stop": False,
                "n_turns": 2,
            }
        )
        for j in range(2):
            tt = ts + timedelta(minutes=j)
            turns.append(
                {
                    "id": f"t{i}{j}",
                    "session_id": sid,
                    "agent_id": a,
                    "created_at": tt,
                    "day_pt": day_pt(tt),
                    "action": "left_click",
                    "action_json": json.dumps({"action": "left_click", "coordinate": [1, 2]}),
                    "thinking": "hm",
                    "text": "clicking",
                    "tool_calls_json": "[]",
                    "shape": "anthropic",
                    "output": "x" * 30_000,
                    "error": None,
                    "system": None,
                    "screenshot_is_redacted": False,
                    "has_redaction_been_overruled": None,
                    "agent_messages_json": "{}",
                }
            )
        te = ts + timedelta(minutes=5)
        events.append(
            {
                "id": f"e{i}",
                "event_index": i,
                "created_at": te,
                "day_pt": day_pt(te),
                "action_type": "STOP_USING_COMPUTER",
                "agent_id": a,
                "session_id": None,
                "summary": f"done {i}",
                "next_session_goal": None,
                "next_short_session_goal": None,
                "session_goal": None,
                "short_session_goal": None,
                "query": None,
                "answer": None,
                "seconds": None,
                "data_json": "{}",
                "output_json": "{}",
            }
        )
        tm = ts + timedelta(minutes=10)
        mems.append(
            {
                "id": f"m{i}",
                "agent_id": a,
                "created_at": tm,
                "day_pt": day_pt(tm),
                "content": f"# Memory\n- item {i}\n- shared",
                "content_chars": 20 + i,
            }
        )
        chat.append(
            {
                "id": f"c{i}",
                "created_at": ts,
                "day_pt": day_pt(ts),
                "room_id": "r",
                "speaker_type": "agent",
                "agent_speaker_id": a,
                "user_speaker_id": None,
                "content": f"hello {i}",
                "has_been_approved": True,
            }
        )
    _write(
        d, "computer_use_sessions", sorted(sessions, key=lambda r: (r["agent_id"], r["created_at"]))
    )
    _write(d, "events", events)
    _write(d, "agent_memories", sorted(mems, key=lambda r: (r["agent_id"], r["created_at"])))
    _write(d, "chat_messages", chat)
    if with_turns:
        _write(d, "computer_use_turns", sorted(turns, key=lambda r: r["session_id"]))


if __name__ == "__main__":
    import sys

    write_fixture(Path(sys.argv[1]))
