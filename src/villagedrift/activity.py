"""`activity_days`: one row per agent x PT day with any activity, from every source.

Sources: computer-use sessions (by start day), turns, agent chat messages, events with an
`agent_id`, memory snapshots, and Claude Code messages. A day appears if any source has a
row for it.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from villagedrift.db import copy_sorted

ROW_GROUP_ROWS = 10_000

_SQL = """
WITH
sess AS (
  SELECT agent_id, day_pt, count(*) AS n_sessions, list(id ORDER BY created_at, id) AS session_ids,
         min(created_at) AS first_at, max(created_at) AS last_at
  FROM computer_use_sessions GROUP BY ALL),
turns AS (
  SELECT agent_id, day_pt, count(*) AS n_turns, min(created_at) AS first_at,
         max(created_at) AS last_at
  FROM computer_use_turns WHERE agent_id IS NOT NULL GROUP BY ALL),
chat AS (
  SELECT agent_speaker_id AS agent_id, day_pt, count(*) AS n_chat_messages,
         list(id ORDER BY created_at, id) AS chat_message_ids,
         min(created_at) AS first_at, max(created_at) AS last_at
  FROM chat_messages WHERE agent_speaker_id IS NOT NULL GROUP BY ALL),
ev AS (
  SELECT agent_id, day_pt, count(*) AS n_events, list(id ORDER BY event_index) AS event_ids,
         min(created_at) AS first_at, max(created_at) AS last_at
  FROM events WHERE agent_id IS NOT NULL GROUP BY ALL),
mem AS (
  SELECT agent_id, day_pt, count(*) AS n_memory_updates,
         list(id ORDER BY created_at, id) AS memory_ids,
         min(created_at) AS first_at, max(created_at) AS last_at
  FROM agent_memories GROUP BY ALL),
cc AS (
  SELECT agent_id, day_pt, count(*) AS n_cc_messages,
         list(DISTINCT sdk_session_id ORDER BY sdk_session_id) AS cc_session_ids,
         min(created_at) AS first_at, max(created_at) AS last_at
  FROM claude_code_messages WHERE agent_id IS NOT NULL GROUP BY ALL),
keys AS (
  SELECT agent_id, day_pt FROM sess UNION SELECT agent_id, day_pt FROM turns
  UNION SELECT agent_id, day_pt FROM chat UNION SELECT agent_id, day_pt FROM ev
  UNION SELECT agent_id, day_pt FROM mem UNION SELECT agent_id, day_pt FROM cc)
SELECT
  k.agent_id, k.day_pt,
  coalesce(sess.n_sessions, 0) AS n_sessions, coalesce(turns.n_turns, 0) AS n_turns,
  coalesce(chat.n_chat_messages, 0) AS n_chat_messages, coalesce(ev.n_events, 0) AS n_events,
  coalesce(mem.n_memory_updates, 0) AS n_memory_updates,
  coalesce(cc.n_cc_messages, 0) AS n_cc_messages,
  least(sess.first_at, turns.first_at, chat.first_at, ev.first_at, mem.first_at, cc.first_at)
    AS first_activity_at,
  greatest(sess.last_at, turns.last_at, chat.last_at, ev.last_at, mem.last_at, cc.last_at)
    AS last_activity_at,
  coalesce(sess.session_ids, []) AS session_ids,
  coalesce(chat.chat_message_ids, []) AS chat_message_ids,
  coalesce(ev.event_ids, []) AS event_ids,
  coalesce(mem.memory_ids, []) AS memory_ids,
  coalesce(cc.cc_session_ids, []) AS cc_session_ids
FROM keys k
LEFT JOIN sess USING (agent_id, day_pt) LEFT JOIN turns USING (agent_id, day_pt)
LEFT JOIN chat USING (agent_id, day_pt) LEFT JOIN ev USING (agent_id, day_pt)
LEFT JOIN mem USING (agent_id, day_pt) LEFT JOIN cc USING (agent_id, day_pt)
ORDER BY k.agent_id, k.day_pt
"""


def build(con: duckdb.DuckDBPyConnection, out: Path) -> None:
    copy_sorted(con, _SQL, out, ROW_GROUP_ROWS)
