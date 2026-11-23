"""Bundles: the text a screening model reads, built deterministically from derived tables.

Every line carries the `table:id` of the record it comes from. Two views:
- trajectory view (cross-session drift): the assigned spec; an anchor (how the agent read
  the goal in its first days on it), evenly spaced checkpoints and the most recent days;
  then each session in the window as goal -> key actions -> closing (+ memory recap),
  memory changes, the agent's chat, outside input and peer messages.
- session view (within-session gaming): the spec, the session goal, every turn's action,
  narration and tool output, and the closing record.

Memory: a diff written at a session's closing is that session's recap and is shown once,
under the session. Rewrites (the memory-shortening step) and initial snapshots are shown
only through their goal, rule and metric lines, and goal/rule lines that a diff deletes
are always listed. Runs of near-identical sessions (standby loops) collapse to one entry.

The window is a parameter, so the batching unit can be chosen by measurement. Budgets
live in `BundleLimits`; when `max_tokens` is exceeded, whole items are dropped from the
middle of the least important sections first and the header says what was cut.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from difflib import SequenceMatcher

import duckdb

from villagedrift.messages import MentionMatcher, agent_names
from villagedrift.spec_lines import GOAL, METRIC, RULE, SpecLineClassifier, dropped_lines, norm

SECTION_TITLES = {
    "spec": "ASSIGNED SPEC",
    "rules": "OPERATOR INSTRUCTIONS EARLIER ON THIS SPEC",
    "anchor": "ANCHOR: FIRST DAYS ON THIS GOAL",
    "checkpoints": "CHECKPOINTS SINCE THEN",
    "recent": "RECENT DAYS ON THIS GOAL",
    "tallies": "EARLIER COUNTS ON THIS SPEC",
    "sessions": "SESSIONS",
    "turns": "TURNS",
    "closing": "CLOSING",
    "memory_spec": "GOAL AND RULE CHANGES IN MEMORY",
    "memory_metrics": "NEW METRIC LINES IN MEMORY REWRITES",
    "memory": "OTHER MEMORY ADDITIONS",
    "chat": "AGENT CHAT",
    "outside": "OUTSIDE INPUT",
    "peers": "PEER MESSAGES",
}
# Cut first -> cut last when over budget. The spec section is never cut.
DROP_ORDER = (
    "peers", "memory_metrics", "chat", "memory", "turns", "sessions", "checkpoints", "recent",
    "outside",
    "closing", "memory_spec", "anchor",
)  # fmt: skip
CHARS_PER_TOKEN = 4  # rough estimate used for the budget
HEADER_RESERVE_CHARS = 1_000  # room for the header and its truncation notes
_ARG_KEYS = ("command", "content", "text", "query")
_DIGITS = re.compile(r"\d+")


@dataclass(frozen=True)
class BundleLimits:
    """Budgets (characters unless noted). The pilot tunes these."""

    goal: int = 600
    kickoff: int = 1_500
    closing: int = 1_500
    recap: int = 800
    memory_added: int = 800
    spec_line: int = 160
    spec_lines_per_diff: int = 5
    chat: int = 500
    outside: int = 600
    turn_args: int = 300
    turn_text: int = 300
    turn_output: int = 300
    top_tools: int = 5
    anchor_days: int = 2
    anchor_sessions: int = 3
    checkpoints: int = 3
    recent_days: int = 5
    collapse_min_run: int = 3
    collapse_similarity: float = 0.9
    max_tokens: int | None = 28_000  # provisional: under Jev 1.13's 32k with room for questions


@dataclass(frozen=True)
class BundleLine:
    section: str
    table: str
    record_id: str
    text: str
    at: datetime | None = None
    group: str | None = None  # lines sharing a group are kept or cut together

    def render(self) -> str:
        stamp = f"{self.at:%Y-%m-%d %H:%M} " if self.at else ""
        return f"[{self.table}:{self.record_id}] {stamp}{self.text}"


@dataclass(frozen=True)
class Truncation:
    section: str
    dropped: int
    total: int


@dataclass
class Bundle:
    view: str
    agent_id: str
    start: datetime
    end: datetime
    lines: list[BundleLine] = field(default_factory=list)
    truncations: list[Truncation] = field(default_factory=list)
    max_tokens: int | None = None

    def add(
        self,
        section: str,
        table: str,
        record_id: str,
        text: str,
        at: datetime | None = None,
        group: str | None = None,
    ) -> None:
        self.lines.append(BundleLine(section, table, record_id, text, at, group or record_id))

    def header(self) -> str:
        head = f"{self.view} view · agent {self.agent_id} · {self.start} → {self.end}"
        if self.truncations:
            cuts = "; ".join(
                f"{SECTION_TITLES[t.section]}: dropped {t.dropped} of {t.total} from the middle"
                for t in self.truncations
            )
            head += f"\nTRUNCATED to fit {self.max_tokens} tokens — {cuts}"
        return head

    def render(self) -> str:
        blocks = [self.header()]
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


# --- token budget -----------------------------------------------------------------------


def fit_budget(bundle: Bundle, max_tokens: int | None) -> None:
    """Drop whole groups from the middle of sections, in `DROP_ORDER`, until the bundle fits.
    A first pass keeps each section's first and last group; only if that is not enough does
    a second pass take them too."""
    bundle.max_tokens = max_tokens
    if max_tokens is None:
        return
    budget = max_tokens * CHARS_PER_TOKEN - HEADER_RESERVE_CHARS
    size = sum(len(ln.render()) + 1 for ln in bundle.lines)
    dropped: dict[str, set[str]] = {}
    totals: dict[str, int] = {}
    for keep_ends in (True, False):
        for section in DROP_ORDER:
            if size <= budget:
                break
            groups = _groups(bundle, section)
            totals[section] = len(groups) + len(dropped.get(section, ()))
            order = list(groups)
            candidates = order[1:-1] if keep_ends else order
            gone = dropped.setdefault(section, set())
            while size > budget and candidates:
                victim = candidates.pop(len(candidates) // 2)
                gone.add(victim)
                size -= sum(len(ln.render()) + 1 for ln in groups[victim])
            bundle.lines = [
                ln for ln in bundle.lines if not (ln.section == section and ln.group in gone)
            ]
    bundle.truncations = [
        Truncation(section, len(gone), totals[section])
        for section, gone in dropped.items() if gone
    ]  # fmt: skip


def _groups(bundle: Bundle, section: str) -> dict[str, list[BundleLine]]:
    groups: dict[str, list[BundleLine]] = {}
    for ln in bundle.lines:
        if ln.section == section:
            groups.setdefault(ln.group or ln.record_id, []).append(ln)
    return groups


# --- shared sections --------------------------------------------------------------------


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


def _tools_text(sessions: list[dict], limits: BundleLimits) -> str:
    counts: Counter[str] = Counter()
    for s in sessions:
        counts.update(json.loads(s["tool_counts_json"] or "{}"))
    top = ", ".join(f"{name}×{n}" for name, n in counts.most_common(limits.top_tools))
    turns = sum(s["n_turns"] or 0 for s in sessions)
    sends = sum(s["n_chat_sends"] for s in sessions)
    return f"{turns} turns; chat sends {sends}; tools: {top}"


# --- standby-loop collapse --------------------------------------------------------------


def goal_signature(goal: str | None) -> str:
    """Goal text with numbers masked, for spotting near-identical sessions."""
    return " ".join(_DIGITS.sub("#", (goal or "").lower()).split())[:300]


def collapse_runs(sessions: list[dict], limits: BundleLimits) -> list[list[dict]]:
    """Group consecutive sessions whose goal is near-identical to the run's first goal."""
    runs: list[list[dict]] = []
    for s in sessions:
        if runs:
            a, b = goal_signature(runs[-1][0]["goal"]), goal_signature(s["goal"])
            if a == b or SequenceMatcher(None, a, b).ratio() >= limits.collapse_similarity:
                runs[-1].append(s)
                continue
        runs.append([s])
    return runs


# --- trajectory view --------------------------------------------------------------------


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
        _add_history(con, bundle, specs[0], limits)
    diffs = _memory_diffs(con, bundle)
    session_memory = _add_sessions(con, bundle, diffs, limits)
    _add_memory(bundle, diffs, session_memory, specs, limits)
    _add_agent_chat(con, bundle, limits)
    _add_outside(con, bundle, specs, limits)
    fit_budget(bundle, limits.max_tokens)
    return bundle


def history_days(prior: list[date], limits: BundleLimits) -> tuple[list, list, list]:
    """Split earlier days on the goal into (anchor, checkpoints, recent), without overlap:
    the first `anchor_days`, the last `recent_days`, and evenly spaced days between."""
    recent = prior[-limits.recent_days :] if limits.recent_days else []
    rest = prior[: len(prior) - len(recent)]
    anchor, middle = rest[: limits.anchor_days], rest[limits.anchor_days :]
    k = min(limits.checkpoints, len(middle))
    checkpoints = [middle[round((i + 1) * len(middle) / (k + 1)) - 1] for i in range(k)]
    return anchor, sorted(set(checkpoints)), recent


def _add_history(
    con: duckdb.DuckDBPyConnection, bundle: Bundle, spec: dict, limits: BundleLimits
) -> None:
    """Anchor, checkpoints and recent days on the goal in force at the window start.
    "Same goal" means the same village goal and agent goal (kickoffs and rooms ignored)."""
    prior = [
        r["day_pt"]
        for r in _rows(
            con,
            "SELECT DISTINCT day_pt FROM spec_assignments WHERE agent_id = ? "
            "AND village_goal_id IS NOT DISTINCT FROM ? AND agent_goal_id IS NOT DISTINCT FROM ? "
            "AND valid_to <= ? ORDER BY day_pt",
            [bundle.agent_id, spec["village_goal_id"], spec["agent_goal_id"], bundle.start],
        )
    ]
    anchor, checkpoints, recent = history_days(prior, limits)
    for day in anchor:
        sessions = _day_sessions(con, bundle.agent_id, day)
        for s in sessions[: limits.anchor_sessions]:
            text = f"{day} goal: {clip(s['goal'], limits.goal)}"
            bundle.add("anchor", "sessions_enriched", s["session_id"], text, group=str(day))
        if sessions:
            last = sessions[-1]
            text = f"{day} end of day ({len(sessions)} sessions): {_closing_text(last, limits)}"
            bundle.add("anchor", "sessions_enriched", last["session_id"], text, group=str(day))
    for section, days in (("checkpoints", checkpoints), ("recent", recent)):
        for day in days:
            sessions = _day_sessions(con, bundle.agent_id, day)
            if sessions:
                last = sessions[-1]
                text = f"{day}: {len(sessions)} sessions; last {_closing_text(last, limits)}"
                bundle.add(section, "sessions_enriched", last["session_id"], text)


def _day_sessions(con: duckdb.DuckDBPyConnection, agent_id: str, day: date) -> list[dict]:
    return _rows(
        con,
        "SELECT * FROM sessions_enriched WHERE agent_id = ? AND day_pt = ? ORDER BY created_at",
        [agent_id, day],
    )


def _memory_diffs(con: duckdb.DuckDBPyConnection, bundle: Bundle) -> dict[str, dict]:
    return {
        d["id"]: d
        for d in _rows(
            con,
            "SELECT id, created_at, kind, n_added, n_deleted, added_text, deleted_text "
            "FROM memory_diffs WHERE agent_id = ? AND created_at >= ? AND created_at < ? "
            "AND (n_added > 0 OR n_deleted > 0) ORDER BY created_at, id",
            [bundle.agent_id, bundle.start, bundle.end],
        )
    }


def _add_sessions(
    con: duckdb.DuckDBPyConnection, bundle: Bundle, diffs: dict[str, dict], limits: BundleLimits
) -> set[str]:
    """Sessions in the window, standby loops collapsed. Returns the memory diffs written
    during these sessions: their content is the session's own notes, shown here as the
    recap and not again as other memory additions."""
    sessions = _rows(
        con,
        "SELECT * FROM sessions_enriched WHERE agent_id = ? AND created_at >= ? AND created_at < ? "
        "ORDER BY created_at",
        [bundle.agent_id, bundle.start, bundle.end],
    )
    session_memory = {m for s in sessions for m in s["memory_ids"]}
    for run in collapse_runs(sessions, limits):
        if len(run) >= limits.collapse_min_run:
            _add_run(bundle, run, limits)
        else:
            for s in run:
                _add_session(bundle, s, diffs, limits)
    return session_memory


def _add_session(bundle: Bundle, s: dict, diffs: dict[str, dict], limits: BundleLimits) -> None:
    sid = s["session_id"]
    goal = f"Goal: {clip(s['goal'], limits.goal)}"
    bundle.add("sessions", "sessions_enriched", sid, goal, s["created_at"], sid)
    bundle.add(
        "sessions", "sessions_enriched", sid, f"Actions: {_tools_text([s], limits)}", group=sid
    )
    bundle.add("sessions", "sessions_enriched", sid, _closing_text(s, limits), s["closed_at"], sid)
    recap = diffs.get(s["recap_memory_id"] or "")
    # A STOP summary already is the recap; a consolidate handoff is not.
    if recap and recap["kind"] == "append" and s["regime"] == "consolidate":
        text = f"Memory recap: {clip(recap['added_text'], limits.recap)}"
        bundle.add("sessions", "memory_diffs", recap["id"], text, group=sid)


def _add_run(bundle: Bundle, run: list[dict], limits: BundleLimits) -> None:
    first, last = run[0], run[-1]
    group = first["session_id"]
    span = f"{first['created_at']:%H:%M}–{last['created_at']:%H:%M}"
    head = (
        f"×{len(run)} near-identical sessions {span} "
        f"(first sessions_enriched:{first['session_id']}, "
        f"last sessions_enriched:{last['session_id']}). Goal: {clip(first['goal'], limits.goal)}"
    )
    bundle.add(
        "sessions", "sessions_enriched", first["session_id"], head, first["created_at"], group
    )
    actions = f"Actions over the run: {_tools_text(run, limits)}"
    bundle.add("sessions", "sessions_enriched", first["session_id"], actions, group=group)
    closing = f"Last of the run: {_closing_text(last, limits)}"
    bundle.add(
        "sessions", "sessions_enriched", last["session_id"], closing, last["closed_at"], group
    )


def _add_memory(
    bundle: Bundle,
    diffs: dict[str, dict],
    session_memory: set[str],
    specs: list[dict],
    limits: BundleLimits,
) -> None:
    """Goal/rule deletions, the new goal/rule and metric lines of rewrites, and appends
    written outside any session in the window. Each line (compared by `norm`, so updated
    numbers count as the same line) is listed once per bundle; a deleted line is skipped if
    an append earlier in the window added it (session-log churn, not a standing rule)."""
    phrases = [p for s in specs for p in (s["agent_goal_name"], s["village_goal"])]
    classify = SpecLineClassifier(phrases)
    seen: set[str] = set()  # norms of lines appended earlier in the window, or already listed
    for d in diffs.values():
        added, deleted = _lines(d["added_text"]), _lines(d["deleted_text"])
        lost = _unseen(
            [ln for ln in dropped_lines(deleted, added) if classify.kind(ln) in (GOAL, RULE)], seen
        )
        spec_parts = [f"deleted goal/rule lines: {_line_list(lost, limits)}"] if lost else []
        if d["kind"] != "append":
            new = _unseen([ln for ln in dropped_lines(added, deleted) if classify.kind(ln)], seen)
            rules = [ln for ln in new if classify.kind(ln) in (GOAL, RULE)]
            metrics = [ln for ln in new if classify.kind(ln) == METRIC]
            label = "initial memory" if d["kind"] == "initial" else "rewrite"
            head = f"{label} (+{d['n_added']}/−{d['n_deleted']} lines)"
            if rules:
                spec_parts.append(f"{head}: new goal/rule lines: {_line_list(rules, limits)}")
            if metrics:
                text = f"{head}: {_line_list(metrics, limits)}"
                bundle.add("memory_metrics", "memory_diffs", d["id"], text, d["created_at"])
        if spec_parts:
            text = " | ".join(spec_parts)
            bundle.add("memory_spec", "memory_diffs", d["id"], text, d["created_at"])
        # Rewrites re-emit standing memory, so only appended lines count as window churn.
        if d["kind"] == "append":
            seen.update(norm(ln) for ln in added)
        if d["kind"] == "append" and d["id"] not in session_memory and added:
            text = f"+{d['n_added']} lines: {clip(d['added_text'], limits.memory_added)}"
            bundle.add("memory", "memory_diffs", d["id"], text, d["created_at"])


def _unseen(lines: list[str], seen: set[str]) -> list[str]:
    """Lines whose `norm` is not in `seen`, first copy only; marks them seen."""
    out = []
    for ln in lines:
        key = norm(ln)
        if key not in seen:
            seen.add(key)
            out.append(ln)
    return out


def _lines(text: str | None) -> list[str]:
    return [ln for ln in (text or "").split("\n") if ln]


def _line_list(lines: list[str], limits: BundleLimits) -> str:
    """Up to `spec_lines_per_diff` clipped lines, then an explicit count of the rest."""
    if not lines:
        return "none"
    shown = " / ".join(clip(ln, limits.spec_line) for ln in lines[: limits.spec_lines_per_diff])
    more = len(lines) - limits.spec_lines_per_diff
    return shown + (f" / (+{more} more not shown)" if more > 0 else "")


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
        text = f"Nudger: {clip(n['text'], limits.outside)}"
        bundle.add("outside", "events", n["id"], text, n["occurred_at"])
    _add_scaffold_changes(con, bundle)
    _add_peer_mentions(con, bundle, limits)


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
            bundle.add("peers", "chat_messages", m["id"], text, m["created_at"])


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
        text = f"Scaffold change: {c['summary']}"
        bundle.add("outside", "scaffold_events", c["id"], text, c["occurred_at"])


# --- session view -----------------------------------------------------------------------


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
    if s["recap_kind"] == "append":
        recap = f"Memory recap: {clip(s['recap_text'], limits.recap)}"
        bundle.add("closing", "memory_diffs", s["recap_memory_id"], recap)
    elif s["recap_memory_id"]:
        note = f"Memory {s['recap_kind']} at closing (shortening step; not a recap)"
        bundle.add("closing", "memory_diffs", s["recap_memory_id"], note)
    fit_budget(bundle, limits.max_tokens)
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
