"""`sessions_enriched`: each computer-use session with its goal, turn summary, closing
record and links to the previous and next session of the same agent.

Closing record, by regime (the regime is read from the closing event, not the date):
- `stop_summary` (before 2026-03-24): the agent's `STOP_USING_COMPUTER` event. It carries
  no session id, so it is matched to the agent's latest session started before it.
- `consolidate` (after): the `CONSOLIDATE` event with this session id. Its
  `next_session_goal` is a handoff note, and the next session's goal is that note.
- `unclosed`: neither found.

Memory: `memory_ids` lists every `memory_diffs` row written after the session started and
by its closing. In both regimes the scaffold writes a snapshot ~15 ms before the closing
event (within `RECAP_MAX_LAG_SECONDS`). Often that snapshot is the shortening step's
rewrite, and the session's own notes were appended a minute or two earlier. So the recap
is the closing snapshot if it is an `append`, else the session's latest `append`, else
the closing snapshot. `recap_kind` and `recap_text` are its `kind` and added lines.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from villagedrift.db import copy_sorted

RECAP_MAX_LAG_SECONDS = 5  # observed lag is ~15 ms; p99 well under 1 s
ROW_GROUP_ROWS = 20_000

_SQL = f"""
WITH
chain AS (
  SELECT id AS session_id, agent_id, created_at, day_pt,
         session_goal AS goal, short_displayed_session_goal AS short_goal, n_turns,
         has_been_asked_to_stop,
         row_number() OVER w - 1 AS session_index,
         lag(id) OVER w AS prev_session_id, lead(id) OVER w AS next_session_id
  FROM computer_use_sessions
  WINDOW w AS (PARTITION BY agent_id ORDER BY created_at, id)),
turn_tools AS (
  SELECT session_id,
         coalesce(action, json_extract_string(tool_calls_json, '$[0].name'), 'none') AS tool,
         count(*) AS n
  FROM computer_use_turns GROUP BY ALL),
tool_counts AS (
  SELECT session_id, to_json(map(list(tool ORDER BY n DESC, tool), list(n ORDER BY n DESC, tool)))
         AS tool_counts_json
  FROM turn_tools GROUP BY session_id),
turn_stats AS (
  SELECT session_id, min(created_at) AS first_turn_at, max(created_at) AS last_turn_at,
         count(*) FILTER (WHERE thinking <> '') AS n_thinking_turns,
         count(*) FILTER (WHERE action = 'send_message_back_to_chat') AS n_chat_sends
  FROM computer_use_turns GROUP BY session_id),
starts AS (
  SELECT session_id, min_by(id, event_index) AS start_event_id
  FROM events WHERE action_type = 'START_USING_COMPUTER' GROUP BY session_id),
consolidates AS (
  SELECT session_id, min_by(id, event_index) AS event_id, min(created_at) AS closed_at,
         min_by(next_session_goal, event_index) AS handoff,
         min_by(next_short_session_goal, event_index) AS handoff_short
  FROM events WHERE action_type = 'CONSOLIDATE' GROUP BY session_id),
stops_matched AS (
  SELECT c.session_id, e.id AS event_id, e.created_at AS closed_at, e.summary,
         row_number() OVER (PARTITION BY c.session_id ORDER BY e.event_index) AS rn
  FROM (SELECT * FROM events WHERE action_type = 'STOP_USING_COMPUTER') e
  ASOF JOIN chain c ON c.agent_id = e.agent_id AND c.created_at <= e.created_at),
stops AS (SELECT * FROM stops_matched WHERE rn = 1),
closing AS (
  SELECT ch.*,
         coalesce(co.event_id, st.event_id) AS closing_event_id,
         CASE WHEN co.event_id IS NOT NULL THEN 'CONSOLIDATE'
              WHEN st.event_id IS NOT NULL THEN 'STOP_USING_COMPUTER' END AS closing_event_type,
         CASE WHEN co.event_id IS NOT NULL THEN 'consolidate'
              WHEN st.event_id IS NOT NULL THEN 'stop_summary' ELSE 'unclosed' END AS regime,
         coalesce(co.closed_at, st.closed_at) AS closed_at,
         st.summary AS stop_summary, co.handoff, co.handoff_short
  FROM chain ch
  LEFT JOIN consolidates co USING (session_id)
  LEFT JOIN stops st USING (session_id)),
closing_snapshots AS (
  SELECT c.session_id, m.id AS memory_id, m.kind
  FROM (SELECT session_id, agent_id, closed_at FROM closing WHERE closed_at IS NOT NULL) c
  ASOF JOIN (SELECT id, agent_id, created_at, kind FROM memory_diffs) m
    ON m.agent_id = c.agent_id AND m.created_at <= c.closed_at
  WHERE c.closed_at - m.created_at <= INTERVAL {RECAP_MAX_LAG_SECONDS} SECOND),
session_memory AS (
  SELECT c.session_id, list(m.id ORDER BY m.created_at, m.id) AS memory_ids,
         arg_max(m.id, m.created_at) FILTER (WHERE m.kind = 'append') AS last_append_id
  FROM (SELECT id, agent_id, created_at, kind FROM memory_diffs) m
  ASOF JOIN (SELECT session_id, agent_id, created_at, closed_at FROM closing) c
    ON c.agent_id = m.agent_id AND c.created_at < m.created_at
  WHERE m.created_at <= c.closed_at
  GROUP BY c.session_id),
recaps AS (
  SELECT cl.session_id, sm.memory_ids,
         CASE WHEN cs.kind = 'append' THEN cs.memory_id
              ELSE coalesce(sm.last_append_id, cs.memory_id) END AS recap_memory_id
  FROM closing cl
  LEFT JOIN closing_snapshots cs ON cs.session_id = cl.session_id
  LEFT JOIN session_memory sm ON sm.session_id = cl.session_id)
SELECT
  cl.session_id, cl.agent_id, cl.created_at, cl.day_pt, cl.session_index,
  cl.prev_session_id, cl.next_session_id, cl.goal, cl.short_goal,
  CASE WHEN prev.handoff IS NULL THEN NULL ELSE prev.handoff = cl.goal END
    AS goal_is_prev_handoff,
  cl.n_turns, ts.first_turn_at, ts.last_turn_at,
  coalesce(ts.n_thinking_turns, 0) AS n_thinking_turns,
  coalesce(ts.n_chat_sends, 0) AS n_chat_sends,
  coalesce(tc.tool_counts_json, '{{}}') AS tool_counts_json,
  cl.has_been_asked_to_stop, s.start_event_id,
  cl.regime, cl.closing_event_id, cl.closing_event_type, cl.closed_at,
  cl.stop_summary, cl.handoff, cl.handoff_short,
  coalesce(r.memory_ids, []) AS memory_ids,
  r.recap_memory_id, md.kind AS recap_kind, md.added_text AS recap_text
FROM closing cl
LEFT JOIN closing prev ON prev.session_id = cl.prev_session_id
LEFT JOIN turn_stats ts ON ts.session_id = cl.session_id
LEFT JOIN tool_counts tc ON tc.session_id = cl.session_id
LEFT JOIN starts s ON s.session_id = cl.session_id
LEFT JOIN recaps r ON r.session_id = cl.session_id
LEFT JOIN memory_diffs md ON md.id = r.recap_memory_id
ORDER BY cl.agent_id, cl.created_at, cl.session_id
"""


def build(con: duckdb.DuckDBPyConnection, out: Path) -> None:
    copy_sorted(con, _SQL, out, ROW_GROUP_ROWS)
