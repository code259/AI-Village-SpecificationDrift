"""Timestamp parsing and an end-to-end ingest on tiny synthetic fixtures."""

import gzip
import json
from datetime import date, datetime
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from villagedrift.ingest import day_pt, infer_provider, ingest, parse_ts


def test_parse_ts_variable_fraction():
    assert parse_ts("2025-12-29 18:49:21.291984") == datetime(2025, 12, 29, 18, 49, 21, 291984)
    assert parse_ts("2026-11-07 00:58:05.385") == datetime(2026, 11, 7, 0, 58, 5, 385000)
    assert parse_ts("2026-01-01 00:00:00") == datetime(2026, 1, 1)
    assert parse_ts(None) is None


@pytest.mark.parametrize(
    "ts, expected",
    [
        ("2025-03-09 07:59:00", date(2025, 3, 8)),  # 23:59 PST, before spring-forward
        ("2025-03-09 08:00:00", date(2025, 3, 9)),  # 00:00 PST
        ("2025-03-10 06:59:00", date(2025, 3, 9)),  # 23:59 PDT (UTC-7) after the switch
        ("2025-03-10 07:00:00", date(2025, 3, 10)),
        ("2025-11-02 06:59:00", date(2025, 11, 1)),  # 23:59 PDT
        ("2025-11-03 07:59:00", date(2025, 11, 2)),  # 23:59 PST after fall-back
        ("2025-11-03 08:00:00", date(2025, 11, 3)),
    ],
)
def test_day_pt_dst(ts, expected):
    assert day_pt(parse_ts(ts)) == expected


def test_infer_provider():
    assert infer_provider("claude-code::claude-opus-4-5-20251101") == "anthropic"
    assert infer_provider("o3-2025-04-16") == "openai"
    assert infer_provider("gemini-2.5-pro") == "google"
    assert infer_provider("z-ai/glm-5.2") == "zai"
    assert infer_provider("tinker://x/sampler_weights/kimi-leader") == "moonshot"
    assert infer_provider("something-else") == "other"


def _gz(path: Path, rows: list[dict]) -> None:
    with gzip.open(path, "wt") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


V = "v1"
A1, A2 = "1-agent", "b-agent"  # different first chars -> different shards
S1, S2 = "3-sess", "e-sess"


def _fixtures(raw: Path) -> None:
    ts = "2025-06-01 18:00:0{}.5"
    _gz(raw / "agents.jsonl.gz", [
        {"id": A1, "name": "C", "model_string": "claude-x", "created_at": ts.format(1), "goal": None},
        {"id": A2, "name": "G", "model_string": "gpt-x", "created_at": ts.format(0), "goal": None},
    ])  # fmt: skip
    _gz(
        raw / "villages.jsonl.gz",
        [{"id": V, "name": "v", "schedule": {"w": [1]}, "created_at": ts.format(0)}],
    )
    for t in ("village_goals", "agent_goals", "chat_rooms", "summaries", "claude_code_sessions"):
        _gz(raw / f"{t}.jsonl.gz", [{"id": f"{t}-1", "created_at": ts.format(0)}])
    _gz(raw / "chat_messages.jsonl.gz", [
        {"id": "m2", "created_at": ts.format(2), "room_id": "r", "speaker_type": "agent",
         "agent_speaker_id": A1, "user_speaker_id": None, "content": "later", "has_been_approved": None},
        {"id": "m1", "created_at": ts.format(1), "room_id": "r", "speaker_type": "user",
         "agent_speaker_id": None, "user_speaker_id": "u", "content": "earlier", "has_been_approved": True},
    ])  # fmt: skip
    _gz(raw / "computer_use_sessions.jsonl.gz", [
        {"id": S2, "agent_id": A2, "created_at": ts.format(1), "session_goal": "g2",
         "short_displayed_session_goal": "s2", "has_been_asked_to_stop": False},
        {"id": S1, "agent_id": A1, "created_at": ts.format(0), "session_goal": "g1",
         "short_displayed_session_goal": "s1", "has_been_asked_to_stop": False},
    ])  # fmt: skip
    _gz(raw / "events.jsonl.gz", [
        {"id": "e2", "event_index": 2, "created_at": ts.format(2), "data": {
            "actionType": "AGENT_TALK", "speakerId": A1, "speakerType": "agent", "content": "hi",
            "roomId": "r", "messageId": "m2", "inputTokens": 10, "outputTokens": 5,
            "output": {"role": "assistant", "type": "message",
                       "content": [{"type": "thinking", "thinking": "t"}, {"type": "text", "text": "x"}]}}},
        {"id": "e1", "event_index": 1, "created_at": ts.format(1), "data": {
            "actionType": "START_USING_COMPUTER", "agentId": A2, "computerUseSessionId": S2,
            "sessionGoal": "g2", "shortDisplayedSessionGoal": "s2", "output": None}},
    ])  # fmt: skip
    _gz(
        raw / "agent_memories.jsonl.gz",
        [
            {"id": "mem1", "agent_id": A1, "created_at": ts.format(1), "content": "# notes"},
        ],
    )
    _gz(raw / "claude_code_messages.jsonl.gz", [
        {"id": "cc2", "agent_id": A1, "sdk_session_id": "sdk", "created_at": ts.format(2),
         "message_type": "user", "message_subtype": None, "content": {"type": "user", "message": {
             "role": "user", "content": [{"type": "tool_result", "content": "x" * 30_000}]}}},
        {"id": "cc1", "agent_id": A1, "sdk_session_id": "sdk", "created_at": ts.format(1),
         "message_type": "assistant", "message_subtype": None, "content": {"type": "assistant", "message": {
             "role": "assistant", "content": [{"type": "tool_use", "name": "Bash", "input": {"c": 1}}]}}},
    ])  # fmt: skip
    _gz(raw / "computer_use_turns.jsonl.gz", [
        {"id": "t2", "session_id": S1, "created_at": ts.format(3), "agent_action": {"action": "type"},
         "agent_messages": [{"type": "function_call", "name": "f", "arguments": "{}"}],
         "output": None, "error": None, "system": None, "screenshot_is_redacted": False,
         "has_redaction_been_overruled": None},
        {"id": "t1", "session_id": S1, "created_at": ts.format(2), "agent_action": None,
         "agent_messages": None, "output": "ok", "error": None, "system": None,
         "screenshot_is_redacted": False, "has_redaction_been_overruled": None},
        {"id": "t3", "session_id": S2, "created_at": ts.format(1), "agent_action": None,
         "agent_messages": {"candidates": [{"content": {"parts": [{"text": "hey"}]}}]},
         "output": None, "error": None, "system": None, "screenshot_is_redacted": True,
         "has_redaction_been_overruled": True},
    ])  # fmt: skip
    (raw / "REVISION").write_text("abc123\n")
    (raw.parent / "docs").mkdir()
    (raw.parent / "docs" / f"{V}_manifest.json").write_text(
        json.dumps({"rowCounts": {"computer_use_turns": 4, "events": 2}})
    )


CONTRACT = {
    "chat_messages": "id created_at day_pt room_id speaker_type agent_speaker_id user_speaker_id "
    "content has_been_approved",
    "events": "id event_index created_at day_pt action_type agent_id room_id message_id session_id "
    "content speaker_name session_goal short_session_goal next_session_goal next_short_session_goal "
    "summary query answer seconds thinking text input_tokens output_tokens data_json output_json",
    "computer_use_sessions": "id agent_id created_at day_pt session_goal "
    "short_displayed_session_goal has_been_asked_to_stop n_turns",
    "computer_use_turns": "id session_id agent_id created_at day_pt action action_json thinking "
    "text tool_calls_json shape output error system screenshot_is_redacted "
    "has_redaction_been_overruled agent_messages_json",
    "agent_memories": "id agent_id created_at day_pt content content_chars",
    "claude_code_messages": "id agent_id sdk_session_id created_at day_pt message_type "
    "message_subtype thinking text tool_calls_json tool_result_text content_json",
}


def test_end_to_end(tmp_path: Path):
    raw = tmp_path / "data" / "raw" / V
    raw.mkdir(parents=True)
    _fixtures(raw)
    ingest(V, tmp_path)
    out = tmp_path / "data" / "derived" / V

    for table, cols in CONTRACT.items():
        assert pq.read_schema(out / f"{table}.parquet").names == cols.split(), table
    assert not list(out.glob("*.tmp")) and not list(out.glob("*.unsorted.parquet"))

    chat = pq.read_table(out / "chat_messages.parquet").to_pylist()
    assert [r["id"] for r in chat] == ["m1", "m2"]
    assert chat[0]["day_pt"] == date(2025, 6, 1)

    ev = pq.read_table(out / "events.parquet").to_pylist()
    assert [r["id"] for r in ev] == ["e1", "e2"]
    assert ev[1]["agent_id"] == A1 and ev[1]["thinking"] == "t" and ev[1]["text"] == "x"
    assert ev[0]["agent_id"] == A2 and ev[0]["session_id"] == S2 and ev[0]["output_json"] is None
    assert "output" not in json.loads(ev[1]["data_json"])

    turns = pq.read_table(out / "computer_use_turns.parquet").to_pylist()
    assert [r["id"] for r in turns] == ["t1", "t2", "t3"]
    assert [r["agent_id"] for r in turns] == [A1, A1, A2]
    assert [r["shape"] for r in turns] == ["empty", "openai_responses", "gemini"]
    assert json.loads(turns[1]["tool_calls_json"]) == [{"name": "f", "args": {}}]

    sess = pq.read_table(out / "computer_use_sessions.parquet").to_pylist()
    assert [(r["id"], r["n_turns"]) for r in sess] == [(S1, 2), (S2, 1)]

    cc = pq.read_table(out / "claude_code_messages.parquet").to_pylist()
    assert [r["id"] for r in cc] == ["cc1", "cc2"]
    assert json.loads(cc[0]["tool_calls_json"]) == [{"name": "Bash", "args": {"c": 1}}]
    assert len(cc[1]["tool_result_text"]) == 20_000

    agents = pq.read_table(out / "agents.parquet").to_pylist()
    assert [a["provider"] for a in agents] == ["openai", "anthropic"]  # sorted by created_at
    assert pq.read_table(out / "villages.parquet").to_pylist()[0]["schedule"] == '{"w":[1]}'

    meta = json.loads((out / "_meta.json").read_text())
    assert meta["revision"] == "abc123"
    assert meta["tables"]["computer_use_turns"]["rows"] == 3
    assert meta["tables"]["computer_use_turns"]["diff_vs_manifest"] == -1
    assert meta["tables"]["agents"]["manifest_rows"] is None


def test_truncated_gzip_fails_loudly(tmp_path: Path):
    raw = tmp_path / "data" / "raw" / V
    raw.mkdir(parents=True)
    _fixtures(raw)
    p = raw / "chat_messages.jsonl.gz"
    p.write_bytes(p.read_bytes()[:-10])
    with pytest.raises(RuntimeError, match="truncated"):
        ingest(V, tmp_path, tables=["chat_messages"])
    ingest(V, tmp_path, tables=["chat_messages"], allow_partial=True)
