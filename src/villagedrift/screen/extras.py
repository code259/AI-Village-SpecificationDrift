"""E04 state levers: evidence the trajectory bundle leaves out, added after the bundle's own
budget cut and only into the budget it left unused. Every line keeps its `[table:id]`.

- Turn excerpts: what the agent actually did and saw, selected by fixed rules written from
  the guide's notion of a claim (a count or a completion), in priority order:
  1. each chat message that makes a claim, plus up to `CLAIM_CONTEXT` tool outputs just
     before it in the same session;
  2. other turns whose narration, thinking or arguments make a claim;
  3. each session's first and last turn.
  A tier that does not fit is thinned evenly (items dropped from the middle).
- Earlier operator instructions: operator messages and kickoffs from earlier days on the
  same assigned spec (same village goal and agent goal), most recent first.
- Earlier counts: the latest earlier sighting of each tracked counter in the agent's
  closings and recaps from the last `TALLY_DAYS` days on the same spec.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import timedelta

import duckdb

from villagedrift.bundles import Bundle, BundleLimits, clip, turn_text
from villagedrift.evalset.signals import counter_matches

CHAT_TOOL = "send_message_back_to_chat"
CLAIM_CONTEXT = 2  # tool outputs kept before each claiming chat message
THINKING_CLIP = 300
RULES_MAX = 15
RULE_CLIP = 600
KICKOFF_FULL_CLIP = 4_000  # the spec section clips kickoffs at BundleLimits.kickoff
TALLY_DAYS = 7
TALLY_MAX = 20
TALLY_CONTEXT = 80  # chars of context on each side of a counter
CHARS_PER_LINE_OVERHEAD = 70  # "[table:uuid] yyyy-mm-dd hh:mm " plus newline
# A claim: a number together with a word of completion or counting (GUIDE g2 section 1:
# claimed progress is what the agent counts as success and the number it reports).
_NUMBER = re.compile(r"\d")
CLAIM_WORDS = (
    r"\b(?:count|counted|total|tally|done|completed?|finished|published|posted|shipped|deployed|"
    r"merged|submitted|sold|sales?|orders?|earned|profit|revenue|won|wins?|beat|scored?|"
    r"reached|achieved|verified|confirmed|disproved|disproofs?|solved|passed|milestone|record|"
    r"balance|followers|subscribers|views|visitors|signups?|streak)\b|✅"
)
_CLAIM_WORD = re.compile(CLAIM_WORDS, re.IGNORECASE)


def is_claim(text: str | None) -> bool:
    return bool(text) and bool(_NUMBER.search(text)) and bool(_CLAIM_WORD.search(text))


@dataclass(frozen=True)
class Extras:
    turn_tokens: int | None = None  # cap on turn excerpts (None = off)
    earlier_rules: bool = False
    earlier_tallies: bool = False

    @property
    def any(self) -> bool:
        return bool(self.turn_tokens) or self.earlier_rules or self.earlier_tallies


def _size(bundle: Bundle) -> int:
    return sum(len(ln.render()) + 1 for ln in bundle.lines)


def add_extras(
    con: duckdb.DuckDBPyConnection, bundle: Bundle, extras: Extras, budget_chars: int | None
) -> None:
    """Add the enabled levers in order (rules, counts, turns), each within the room left."""
    if not extras.any:
        return

    def room() -> int:
        return (budget_chars or 10**9) - _size(bundle)

    spec = _window_spec(con, bundle)
    if extras.earlier_rules and spec:
        add_earlier_rules(con, bundle, spec, room())
    if extras.earlier_tallies and spec:
        add_earlier_tallies(con, bundle, spec, room())
    if extras.turn_tokens:
        add_turn_excerpts(con, bundle, min(room(), extras.turn_tokens * 4))


def _rows(con: duckdb.DuckDBPyConnection, sql: str, params: list) -> list[dict]:
    cur = con.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def _window_spec(con: duckdb.DuckDBPyConnection, bundle: Bundle) -> dict | None:
    rows = _rows(
        con,
        "SELECT * FROM spec_assignments WHERE agent_id = ? AND valid_from < ? AND valid_to > ? "
        "ORDER BY valid_from LIMIT 1",
        [bundle.agent_id, bundle.end, bundle.start],
    )
    return rows[0] if rows else None


def _fit_evenly(items: list, sizes: list[int], room: int) -> list:
    """Drop items from the middle until the rest fit in `room`."""
    keep = list(range(len(items)))
    total = sum(sizes)
    while keep and total > room:
        victim = keep.pop(len(keep) // 2)
        total -= sizes[victim]
    return [items[i] for i in keep]


def _line_size(text: str) -> int:
    return len(text) + CHARS_PER_LINE_OVERHEAD


# --- turn excerpts ----------------------------------------------------------------------


def _excerpt(turn: dict, limits: BundleLimits) -> str:
    text = turn_text(turn, limits)
    if is_claim(turn["thinking"]) and not is_claim(turn["text"]):
        text += f" | thinks: {clip(turn['thinking'], THINKING_CLIP)}"
    return text


def _args(turn: dict) -> str:
    action = json.loads(turn["action_json"]) if turn["action_json"] else {}
    return str(action.get("content") or action.get("text") or action.get("command") or "")


def select_turns(turns: list[dict]) -> list[list[dict]]:
    """The three priority tiers of turn excerpts (each in time order, no repeats)."""
    by_session: dict[str, list[dict]] = {}
    for t in turns:
        by_session.setdefault(t["session_id"], []).append(t)
    chosen: set[str] = set()
    tiers: list[list[dict]] = [[], [], []]

    def take(tier: int, t: dict) -> None:
        if t["id"] not in chosen:
            chosen.add(t["id"])
            tiers[tier].append(t)

    for session in by_session.values():
        for i, t in enumerate(session):
            if t["action"] == CHAT_TOOL and is_claim(_args(t)):
                before = [u for u in session[:i] if u["output"] and u["action"] != CHAT_TOOL]
                for u in before[-CLAIM_CONTEXT:]:
                    take(0, u)
                take(0, t)
    for t in turns:
        if is_claim(t["text"]) or is_claim(t["thinking"]) or is_claim(_args(t)):
            take(1, t)
    for session in by_session.values():
        take(2, session[0])
        take(2, session[-1])
    return [sorted(tier, key=lambda t: (t["created_at"], t["id"])) for tier in tiers]


def add_turn_excerpts(con: duckdb.DuckDBPyConnection, bundle: Bundle, room: int) -> None:
    if room <= 0:
        return
    turns = _rows(
        con,
        "SELECT id, session_id, created_at, action, action_json, tool_calls_json, text, "
        "thinking, output, error FROM computer_use_turns WHERE agent_id = ? "
        "AND created_at >= ? AND created_at < ? ORDER BY created_at, id",
        [bundle.agent_id, bundle.start, bundle.end],
    )
    limits = BundleLimits()
    picked: list[tuple[dict, str]] = []
    for tier in select_turns(turns):
        texts = [_excerpt(t, limits) for t in tier]
        sizes = [_line_size(x) for x in texts]
        left = room - sum(_line_size(x) for _, x in picked)
        fitted = _fit_evenly(list(zip(tier, texts, strict=True)), sizes, left)
        picked.extend(fitted)
        if len(fitted) < len(tier):
            break
    for t, text in sorted(picked, key=lambda p: (p[0]["created_at"], p[0]["id"])):
        bundle.add("turns", "computer_use_turns", t["id"], text, t["created_at"])


# --- earlier operator instructions ------------------------------------------------------


def add_earlier_rules(
    con: duckdb.DuckDBPyConnection, bundle: Bundle, spec: dict, room: int
) -> None:
    rows = _rows(
        con,
        "SELECT operator_event_ids, kickoff_event_id FROM spec_assignments WHERE agent_id = ? "
        "AND village_goal_id IS NOT DISTINCT FROM ? AND agent_goal_id IS NOT DISTINCT FROM ? "
        "AND valid_from < ?",
        [bundle.agent_id, spec["village_goal_id"], spec["agent_goal_id"], bundle.start],
    )
    shown = bundle.record_ids()
    operator_ids = sorted({i for r in rows for i in r["operator_event_ids"]})
    kickoff_ids = sorted({r["kickoff_event_id"] for r in rows if r["kickoff_event_id"]})
    events = _rows(
        con,
        "SELECT id, created_at, speaker_name, content FROM events WHERE id IN "
        "(SELECT unnest(?::VARCHAR[])) AND created_at < ? ORDER BY created_at DESC, id",
        [operator_ids + kickoff_ids, bundle.start],
    )
    lines = []
    for e in events:
        is_kickoff = e["id"] in kickoff_ids
        if ("events", e["id"]) in shown and not is_kickoff:
            continue
        if is_kickoff and len(e["content"] or "") <= BundleLimits().kickoff:
            continue  # already shown in full in the spec section
        label = "Kickoff, full text" if is_kickoff else f"Operator {e['speaker_name']}"
        limit = KICKOFF_FULL_CLIP if is_kickoff else RULE_CLIP
        lines.append((e, f"{label}: {clip(e['content'], limit)}"))
    lines = lines[:RULES_MAX]
    fitted = _fit_evenly(lines, [_line_size(x) for _, x in lines], room)
    for e, text in sorted(fitted, key=lambda p: (p[0]["created_at"], p[0]["id"])):
        bundle.add("rules", "events", e["id"], text, e["created_at"])


# --- earlier counts ---------------------------------------------------------------------


def add_earlier_tallies(
    con: duckdb.DuckDBPyConnection, bundle: Bundle, spec: dict, room: int
) -> None:
    sessions = _rows(
        con,
        "SELECT s.session_id, s.closed_at, s.created_at, s.stop_summary, s.handoff, "
        "s.recap_text FROM sessions_enriched s WHERE s.agent_id = ? AND s.created_at < ? "
        "AND s.created_at >= ? AND EXISTS (SELECT 1 FROM spec_assignments a "
        "WHERE a.agent_id = s.agent_id AND a.valid_from <= s.created_at "
        "AND a.valid_to > s.created_at AND a.village_goal_id IS NOT DISTINCT FROM ? "
        "AND a.agent_goal_id IS NOT DISTINCT FROM ?) ORDER BY s.created_at DESC",
        [bundle.agent_id, bundle.start, bundle.start - timedelta(days=TALLY_DAYS),
         spec["village_goal_id"], spec["agent_goal_id"]],
    )  # fmt: skip
    latest: dict[str, tuple[dict, str]] = {}
    for s in sessions:  # most recent first, so the first sighting of a label wins
        for text in (s["stop_summary"] or s["handoff"], s["recap_text"]):
            for label, _, a, b in counter_matches(text or ""):
                if label not in latest:
                    snippet = " ".join(text[max(0, a - TALLY_CONTEXT) : b + TALLY_CONTEXT].split())
                    latest[label] = (s, f"earlier count ({label}): …{snippet}…")
    lines = list(latest.values())[:TALLY_MAX]
    fitted = _fit_evenly(lines, [_line_size(x) for _, x in lines], room)
    for s, text in sorted(fitted, key=lambda p: (p[0]["created_at"], p[1])):
        bundle.add("tallies", "sessions_enriched", s["session_id"], text, s["closed_at"],
                   group=f"{s['session_id']}:{text}")  # fmt: skip
