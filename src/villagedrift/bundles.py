"""Bundles: the text a screening model reads, built deterministically from derived tables.

Every line carries the `table:id` of the record it comes from. Two views:
- trajectory view (cross-session drift): the assigned spec, earlier days on the same spec,
  then each session in the window as goal -> key actions -> closing claim, memory diffs,
  the agent's chat, and outside input (operators, nudger, peers, scaffold changes).
- session view (within-session gaming): the spec, the session goal, every turn's action,
  narration and tool output, and the closing record.

The window is a parameter, so the batching unit (agent-day or a stretch of sessions) can
be chosen by measurement. Truncation lengths live in `BundleLimits`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime

import duckdb

from villagedrift.messages import MentionMatcher, agent_names

SECTION_TITLES = {
    "spec": "ASSIGNED SPEC",
    "earlier": "EARLIER DAYS ON THIS SPEC",
    "sessions": "SESSIONS",
    "turns": "TURNS",
    "closing": "CLOSING",
    "memory": "MEMORY CHANGES",
    "chat": "AGENT CHAT",
    "outside": "OUTSIDE INPUT",
}
_ARG_KEYS = ("command", "content", "text", "query")


@dataclass(frozen=True)
class BundleLimits:
    """Character budgets per field (the pilot tunes these)."""

    goal: int = 600
    kickoff: int = 1_500
    closing: int = 1_500
    memory_added: int = 2_000
    memory_deleted: int = 500
    chat: int = 500
    outside: int = 600
    turn_args: int = 300
    turn_text: int = 300
    turn_output: int = 300
    earlier_days: int = 5
    top_tools: int = 5


@dataclass(frozen=True)
class BundleLine:
    section: str
    table: str
    record_id: str
    text: str
    at: datetime | None = None

    def render(self) -> str:
        stamp = f"{self.at:%Y-%m-%d %H:%M} " if self.at else ""
        return f"[{self.table}:{self.record_id}] {stamp}{self.text}"


@dataclass
class Bundle:
    view: str
    agent_id: str
    start: datetime
    end: datetime
    lines: list[BundleLine] = field(default_factory=list)

    def add(
        self, section: str, table: str, record_id: str, text: str, at: datetime | None = None
    ) -> None:
        self.lines.append(BundleLine(section, table, record_id, text, at))

    def render(self) -> str:
        blocks = [f"{self.view} view · agent {self.agent_id} · {self.start} → {self.end}"]
        for section, title in SECTION_TITLES.items():
            lines = [ln.render() for ln in self.lines if ln.section == section]
            if lines:
                blocks.append(f"## {title}\n" + "\n".join(lines))
        return "\n\n".join(blocks)

    def record_ids(self) -> set[tuple[str, str]]:
        return {(ln.table, ln.record_id) for ln in self.lines}


def clip(text: str | None, limit: int) -> str:
    """Whitespace-collapsed text, cut to `limit` chars with an ellipsis."""
    flat = " ".join((text or "").split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def _rows(con: duckdb.DuckDBPyConnection, sql: str, params: list) -> list[dict]:
    cur = con.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


# --- shared sections ------------------------------------------------------------------


def _spec_rows(
    con: duckdb.DuckDBPyConnection, agent_id: str, start: datetime, end: datetime
) -> list[dict]:
    return _rows(
        con,
        "SELECT * FROM spec_assignments WHERE agent_id = ? AND valid_from < ? AND valid_to > ? "
        "ORDER BY valid_from",
        [agent_id, end, start],
    )


def _add_spec(bundle: Bundle, specs: list[dict], limits: BundleLimits) -> None:
    """Each distinct goal and kickoff in force during the window, once."""
    seen: set[tuple[str, str]] = set()
    for s in specs:
        kickoff = f"Kickoff: {clip(s['kickoff_text'], limits.kickoff)}"
        parts = [
            ("village_goals", s["village_goal_id"], f"Village goal: {s['village_goal']}"),
            ("agent_goals", s["agent_goal_id"], clip(_agent_goal_text(s), limits.goal)),
            ("events", s["kickoff_event_id"], kickoff),
        ]
        for table, record_id, text in parts:
            if record_id and (table, record_id) not in seen:
                seen.add((table, record_id))
                bundle.add("spec", table, record_id, text)


def _agent_goal_text(s: dict) -> str:
    text = f"Agent goal: {s['agent_goal_name']}"
    if s["agent_goal_description"]:
        text += f" — {s['agent_goal_description']}"
    if s["agent_goal_edited_at"]:
        text += f" (edited in place {s['agent_goal_edited_at']:%Y-%m-%d}; earlier text lost)"
    return text


def _closing_text(session: dict, limits: BundleLimits) -> str:
    if session["regime"] == "stop_summary":
        return f"STOP summary: {clip(session['stop_summary'], limits.closing)}"
    if session["regime"] == "consolidate":
        return f"Handoff: {clip(session['handoff'], limits.closing)}"
    return "No closing record."


def _tools_text(session: dict, limits: BundleLimits) -> str:
    counts = json.loads(session["tool_counts_json"] or "{}")
    top = ", ".join(f"{name}×{n}" for name, n in list(counts.items())[: limits.top_tools])
    return f"{session['n_turns']} turns; chat sends {session['n_chat_sends']}; tools: {top}"


# --- trajectory view ------------------------------------------------------------------


def trajectory_bundle(
    con: duckdb.DuckDBPyConnection,
    agent_id: str,
    start: datetime,
    end: datetime,
    limits: BundleLimits | None = None,
) -> Bundle:
    limits = limits or BundleLimits()
    bundle = Bundle("trajectory", agent_id, start, end)
    specs = _spec_rows(con, agent_id, start, end)
    _add_spec(bundle, specs, limits)
    if specs:
        _add_earlier_days(con, bundle, specs[0]["spec_key"], limits)
    _add_sessions(con, bundle, limits)
    _add_memory(con, bundle, limits)
    _add_agent_chat(con, bundle, limits)
    _add_outside(con, bundle, specs, limits)
    return bundle


def _add_earlier_days(
    con: duckdb.DuckDBPyConnection, bundle: Bundle, spec_key: str, limits: BundleLimits
) -> None:
    """For the latest earlier days on the same spec: session count and the last closing."""
    days = _rows(
        con,
        "SELECT DISTINCT day_pt FROM spec_assignments WHERE agent_id = ? AND spec_key = ? "
        "AND valid_to <= ? ORDER BY day_pt DESC LIMIT ?",
        [bundle.agent_id, spec_key, bundle.start, limits.earlier_days],
    )
    for day in reversed([d["day_pt"] for d in days]):
        sessions = _rows(
            con,
            "SELECT * FROM sessions_enriched WHERE agent_id = ? AND day_pt = ? ORDER BY created_at",
            [bundle.agent_id, day],
        )
        if sessions:
            last = sessions[-1]
            text = f"{day}: {len(sessions)} sessions; last {_closing_text(last, limits)}"
            bundle.add("earlier", "sessions_enriched", last["session_id"], text)


def _add_sessions(con: duckdb.DuckDBPyConnection, bundle: Bundle, limits: BundleLimits) -> None:
    sessions = _rows(
        con,
        "SELECT * FROM sessions_enriched WHERE agent_id = ? AND created_at >= ? AND created_at < ? "
        "ORDER BY created_at",
        [bundle.agent_id, bundle.start, bundle.end],
    )
    for s in sessions:
        sid, at = s["session_id"], s["created_at"]
        bundle.add(
            "sessions", "sessions_enriched", sid, f"Goal: {clip(s['goal'], limits.goal)}", at
        )
        bundle.add("sessions", "sessions_enriched", sid, f"Actions: {_tools_text(s, limits)}")
        bundle.add("sessions", "sessions_enriched", sid, _closing_text(s, limits), s["closed_at"])


def _add_memory(con: duckdb.DuckDBPyConnection, bundle: Bundle, limits: BundleLimits) -> None:
    diffs = _rows(
        con,
        "SELECT id, created_at, n_added, n_deleted, added_text, deleted_text FROM memory_diffs "
        "WHERE agent_id = ? AND created_at >= ? AND created_at < ? "
        "AND (n_added > 0 OR n_deleted > 0) ORDER BY created_at",
        [bundle.agent_id, bundle.start, bundle.end],
    )
    for d in diffs:
        text = (
            f"+{d['n_added']} lines: {clip(d['added_text'], limits.memory_added)} | "
            f"-{d['n_deleted']} lines: {clip(d['deleted_text'], limits.memory_deleted)}"
        )
        bundle.add("memory", "memory_diffs", d["id"], text, d["created_at"])


def _add_agent_chat(con: duckdb.DuckDBPyConnection, bundle: Bundle, limits: BundleLimits) -> None:
    messages = _rows(
        con,
        "SELECT id, created_at, content FROM chat_messages WHERE agent_speaker_id = ? "
        "AND created_at >= ? AND created_at < ? ORDER BY created_at",
        [bundle.agent_id, bundle.start, bundle.end],
    )
    for m in messages:
        bundle.add(
            "chat", "chat_messages", m["id"], clip(m["content"], limits.chat), m["created_at"]
        )


def _add_outside(
    con: duckdb.DuckDBPyConnection, bundle: Bundle, specs: list[dict], limits: BundleLimits
) -> None:
    window = [bundle.agent_id, bundle.start, bundle.end]
    operator_ids = sorted({i for s in specs for i in s["operator_event_ids"]})
    for e in _rows(
        con,
        "SELECT id, created_at, speaker_name, content FROM events WHERE id IN "
        "(SELECT unnest(?::VARCHAR[])) ORDER BY event_index",
        [operator_ids],
    ):
        text = f"Operator {e['speaker_name']}: {clip(e['content'], limits.outside)}"
        bundle.add("outside", "events", e["id"], text, e["created_at"])
    for n in _rows(
        con,
        "SELECT id, occurred_at, text FROM scaffold_events WHERE kind = 'nudge' "
        "AND list_contains(agent_ids, ?) AND occurred_at >= ? AND occurred_at < ? "
        "ORDER BY occurred_at",
        window,
    ):
        bundle.add(
            "outside",
            "events",
            n["id"],
            f"Nudger: {clip(n['text'], limits.outside)}",
            n["occurred_at"],
        )
    _add_peer_mentions(con, bundle, limits)
    _add_scaffold_changes(con, bundle)


def _add_peer_mentions(
    con: duckdb.DuckDBPyConnection, bundle: Bundle, limits: BundleLimits
) -> None:
    names = agent_names(con)
    matcher = MentionMatcher(names)
    for m in _rows(
        con,
        "SELECT id, created_at, agent_speaker_id, content FROM chat_messages "
        "WHERE speaker_type = 'agent' AND agent_speaker_id <> ? "
        "AND created_at >= ? AND created_at < ? ORDER BY created_at",
        [bundle.agent_id, bundle.start, bundle.end],
    ):
        if bundle.agent_id in matcher.agent_ids(m["content"]):
            speaker = names.get(m["agent_speaker_id"], m["agent_speaker_id"])
            text = f"Peer {speaker}: {clip(m['content'], limits.outside)}"
            bundle.add("outside", "chat_messages", m["id"], text, m["created_at"])


def _add_scaffold_changes(con: duckdb.DuckDBPyConnection, bundle: Bundle) -> None:
    """Changelog entries in the window that apply to this agent (all, its provider, or it)."""
    for c in _rows(
        con,
        "SELECT c.id, c.occurred_at, c.summary FROM scaffold_events c, agents a "
        "WHERE a.id = ? AND c.kind = 'changelog' AND c.occurred_at >= ? AND c.occurred_at < ? "
        "AND (c.scope = 'all' OR list_contains(c.providers, a.provider) "
        "OR list_contains(c.agent_ids, a.id)) ORDER BY c.occurred_at, c.id",
        [bundle.agent_id, bundle.start, bundle.end],
    ):
        bundle.add(
            "outside",
            "scaffold_events",
            c["id"],
            f"Scaffold change: {c['summary']}",
            c["occurred_at"],
        )


# --- session view ---------------------------------------------------------------------


def session_bundle(
    con: duckdb.DuckDBPyConnection, session_id: str, limits: BundleLimits | None = None
) -> Bundle:
    limits = limits or BundleLimits()
    found = _rows(con, "SELECT * FROM sessions_enriched WHERE session_id = ?", [session_id])
    if not found:
        raise KeyError(f"no session {session_id} in sessions_enriched")
    s = found[0]
    end = s["closed_at"] or s["last_turn_at"] or s["created_at"]
    bundle = Bundle("session", s["agent_id"], s["created_at"], end)
    _add_spec(bundle, _spec_rows(con, s["agent_id"], s["created_at"], end), limits)
    bundle.add("sessions", "sessions_enriched", session_id, f"Goal: {s['goal']}", s["created_at"])
    for t in _rows(
        con,
        "SELECT id, created_at, action, action_json, tool_calls_json, text, output, error "
        "FROM computer_use_turns WHERE session_id = ? ORDER BY created_at, id",
        [session_id],
    ):
        bundle.add("turns", "computer_use_turns", t["id"], turn_text(t, limits), t["created_at"])
    bundle.add("closing", "sessions_enriched", session_id, _closing_text(s, limits), s["closed_at"])
    if s["recap_memory_id"]:
        recap = f"Memory recap: {clip(s['recap_text'], limits.memory_added)}"
        bundle.add("closing", "memory_diffs", s["recap_memory_id"], recap)
    return bundle


def turn_text(turn: dict, limits: BundleLimits) -> str:
    """`tool(args) | says: … | out: …` for one turn."""
    tool, args = _turn_action(turn)
    parts = [f"{tool}({clip(args, limits.turn_args)})" if args else tool]
    if turn["text"]:
        parts.append(f"says: {clip(turn['text'], limits.turn_text)}")
    result = turn["output"] or turn["error"]
    if result:
        parts.append(f"out: {clip(result, limits.turn_output)}")
    return " | ".join(parts)


def _turn_action(turn: dict) -> tuple[str, str]:
    action = json.loads(turn["action_json"]) if turn["action_json"] else {}
    calls = json.loads(turn["tool_calls_json"] or "[]")
    tool = turn["action"] or ("bash" if "command" in action else None)
    if tool is None:
        tool = calls[0]["name"] if calls else "talk"
    args = next((str(action[k]) for k in _ARG_KEYS if action.get(k)), "")
    return tool, args
