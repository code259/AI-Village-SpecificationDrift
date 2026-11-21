"""`spec_assignments`: the assigned spec in force for each agent, per active PT day.

The spec has three persistent parts: the village goal, the agent's individual goal and
the goal kickoff message in the agent's chat room. One row is one interval of one agent's
active day over which all three, and the agent's room, are constant. A day is split
wherever one of them changes. Other operator messages are point instructions: each row
lists the ones posted during it that address the agent (by name, or unaddressed in its
room).

Inference rules (the data has no explicit record of these):
- Room: the room of the agent's latest `AGENT_TALK` or `ENTER_ROOM` event; `#general`
  before the first one.
- Kickoff: per village goal and room, the first operator message in that room posted from
  `KICKOFF_LEAD` before the goal starts to `KICKOFF_LAG` after, at least
  `KICKOFF_MIN_CHARS` long and mentioning "goal". It is in force from when it is posted
  until the goal ends. Per-agent and per-room goal overrides that the scaffold injected
  into prompts are not in the dataset; a kickoff posted to the room is the visible part.
- An agent goal whose `updated_at` is more than `EDIT_TOLERANCE` after `created_at` was
  edited in place; only the edited text survives (`agent_goal_edited_at`).
"""

from __future__ import annotations

import bisect
import hashlib
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import pairwise
from pathlib import Path

import duckdb
import pyarrow as pa

from villagedrift.clock import day_start_utc
from villagedrift.db import write_table
from villagedrift.messages import MentionMatcher, agent_names, human_role, operator_names

KICKOFF_LEAD = timedelta(hours=2)
KICKOFF_LAG = timedelta(hours=24)
KICKOFF_MIN_CHARS = 150
EDIT_TOLERANCE = timedelta(minutes=1)
GENERAL_ROOM = "general"
SPEC_KEY_HEX = 12
SPEC_PARTS = ("village_goal", "agent_goal", "room", "kickoff")

LIST = pa.list_(pa.string())
S, LS, TS = pa.string(), pa.large_string(), pa.timestamp("us")
SCHEMA = pa.schema(
    [
        ("agent_id", S), ("day_pt", pa.date32()), ("valid_from", TS), ("valid_to", TS),
        ("spec_key", S), ("village_goal_id", S), ("village_goal", LS), ("agent_goal_id", S),
        ("agent_goal_name", LS), ("agent_goal_short_name", S), ("agent_goal_description", LS),
        ("agent_goal_edited_at", TS), ("room_id", S), ("room_event_id", S),
        ("kickoff_event_id", S), ("kickoff_text", LS), ("operator_event_ids", LIST),
        ("changed", LIST),
    ]
)  # fmt: skip


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime | None  # None = still in force

    def contains(self, t: datetime) -> bool:
        return self.start <= t and (self.end is None or t < self.end)


@dataclass(frozen=True)
class VillageGoal:
    id: str
    text: str
    window: Window


@dataclass(frozen=True)
class AgentGoal:
    id: str
    agent_id: str
    name: str
    short_name: str | None
    description: str | None
    edited_at: datetime | None
    window: Window


@dataclass(frozen=True)
class RoomSignal:
    at: datetime
    room_id: str
    event_id: str | None  # None for the default room


@dataclass(frozen=True)
class OperatorMessage:
    event_id: str
    at: datetime
    room_id: str | None
    text: str
    mentioned: tuple[str, ...]


@dataclass(frozen=True)
class SpecState:
    village_goal: VillageGoal | None
    agent_goal: AgentGoal | None
    room: RoomSignal
    kickoff: OperatorMessage | None

    def key(self) -> tuple[str | None, str | None, str, str | None]:
        """Ids of the parts, in `SPEC_PARTS` order."""
        return (
            self.village_goal.id if self.village_goal else None,
            self.agent_goal.id if self.agent_goal else None,
            self.room.room_id,
            self.kickoff.event_id if self.kickoff else None,
        )


@dataclass(frozen=True)
class SpecInputs:
    village_goals: list[VillageGoal]
    agent_goals: dict[str, list[AgentGoal]]
    rooms: dict[str, list[RoomSignal]]
    general_room_id: str
    operator_messages: list[OperatorMessage]
    kickoffs: dict[tuple[str, str], OperatorMessage]  # (village goal id, room id) -> message
    active_days: dict[str, list[date]]


# --- inference ----------------------------------------------------------------


def detect_kickoffs(
    goals: Iterable[VillageGoal], messages: list[OperatorMessage]
) -> dict[tuple[str, str], OperatorMessage]:
    """First qualifying operator message per (goal, room); see module docstring."""
    found: dict[tuple[str, str], OperatorMessage] = {}
    for goal in goals:
        lo, hi = goal.window.start - KICKOFF_LEAD, goal.window.start + KICKOFF_LAG
        for msg in messages:  # sorted by time
            if not lo <= msg.at <= hi or msg.room_id is None:
                continue
            if len(msg.text) >= KICKOFF_MIN_CHARS and "goal" in msg.text.lower():
                found.setdefault((goal.id, msg.room_id), msg)
    return found


def collapse_rooms(signals: Iterable[RoomSignal]) -> list[RoomSignal]:
    """Keep only the signals where the room changes (input sorted by time)."""
    out: list[RoomSignal] = []
    for s in signals:
        if not out or out[-1].room_id != s.room_id:
            out.append(s)
    return out


def _latest[T](items: list[T], times: list[datetime], t: datetime) -> T | None:
    """The last item whose time is <= t, or None (items sorted by time)."""
    i = bisect.bisect_right(times, t)
    return items[i - 1] if i else None


class AgentTimeline:
    """Answers "what spec is in force for this agent at time t"."""

    def __init__(self, agent_id: str, inputs: SpecInputs) -> None:
        self.inputs = inputs
        self.goals = inputs.agent_goals.get(agent_id, [])
        self.rooms = inputs.rooms.get(agent_id, [])
        self.room_times = [r.at for r in self.rooms]
        self.default_room = RoomSignal(datetime.min, inputs.general_room_id, None)

    def change_points(self) -> list[datetime]:
        points: set[datetime] = set()
        for w in [g.window for g in self.inputs.village_goals] + [g.window for g in self.goals]:
            points.add(w.start)
            if w.end is not None:
                points.add(w.end)
        points.update(r.at for r in self.rooms)
        points.update(k.at for k in self.inputs.kickoffs.values())
        return sorted(points)

    def state_at(self, t: datetime) -> SpecState:
        village_goal = _in_force(self.inputs.village_goals, t)
        room = _latest(self.rooms, self.room_times, t) or self.default_room
        kickoff = None
        if village_goal is not None:
            candidate = self.inputs.kickoffs.get((village_goal.id, room.room_id))
            if candidate is not None and candidate.at <= t:
                kickoff = candidate
        return SpecState(village_goal, _in_force(self.goals, t), room, kickoff)


def _in_force[G: (VillageGoal, AgentGoal)](goals: list[G], t: datetime) -> G | None:
    """The latest-starting goal whose window contains t."""
    live = [g for g in goals if g.window.contains(t)]
    return max(live, key=lambda g: g.window.start) if live else None


# --- segmentation -------------------------------------------------------------


@dataclass(frozen=True)
class Segment:
    day: date
    start: datetime
    end: datetime
    state: SpecState


def day_segments(timeline: AgentTimeline, day: date, points: list[datetime]) -> list[Segment]:
    """Split one PT day at the change points inside it; merge equal neighbours."""
    lo, hi = day_start_utc(day), day_start_utc(day + timedelta(days=1))
    inner = points[bisect.bisect_right(points, lo) : bisect.bisect_left(points, hi)]
    bounds = [lo, *inner, hi]
    segments: list[Segment] = []
    for start, end in pairwise(bounds):
        state = timeline.state_at(start)
        if segments and segments[-1].state.key() == state.key():
            segments[-1] = Segment(day, segments[-1].start, end, segments[-1].state)
        else:
            segments.append(Segment(day, start, end, state))
    return segments


def changed_parts(prev: SpecState | None, cur: SpecState) -> list[str]:
    if prev is None:
        return ["start"]
    return [n for n, a, b in zip(SPEC_PARTS, prev.key(), cur.key(), strict=True) if a != b]


def spec_key(state: SpecState) -> str:
    vg, ag, _room, kickoff = state.key()
    raw = f"{vg}|{ag}|{kickoff}".encode()
    return hashlib.sha1(raw).hexdigest()[:SPEC_KEY_HEX]


def addressed_messages(
    messages: list[OperatorMessage], times: list[datetime], agent_id: str, seg: Segment
) -> list[str]:
    """Operator messages in the segment naming the agent, or naming no one in its room."""
    lo, hi = bisect.bisect_left(times, seg.start), bisect.bisect_left(times, seg.end)
    return [
        m.event_id
        for m in messages[lo:hi]
        if agent_id in m.mentioned or (not m.mentioned and m.room_id == seg.state.room.room_id)
    ]


def segment_row(agent_id: str, seg: Segment, changed: list[str], operator_ids: list[str]) -> dict:
    st = seg.state
    vg, ag, kickoff = st.village_goal, st.agent_goal, st.kickoff
    return {
        "agent_id": agent_id, "day_pt": seg.day, "valid_from": seg.start, "valid_to": seg.end,
        "spec_key": spec_key(st), "village_goal_id": vg and vg.id,
        "village_goal": vg and vg.text, "agent_goal_id": ag and ag.id,
        "agent_goal_name": ag and ag.name, "agent_goal_short_name": ag and ag.short_name,
        "agent_goal_description": ag and ag.description,
        "agent_goal_edited_at": ag and ag.edited_at, "room_id": st.room.room_id,
        "room_event_id": st.room.event_id, "kickoff_event_id": kickoff and kickoff.event_id,
        "kickoff_text": kickoff and kickoff.text, "operator_event_ids": operator_ids,
        "changed": changed,
    }  # fmt: skip


def assignment_rows(inputs: SpecInputs) -> list[dict]:
    kickoff_ids = {k.event_id for k in inputs.kickoffs.values()}
    messages = [m for m in inputs.operator_messages if m.event_id not in kickoff_ids]
    times = [m.at for m in messages]
    rows = []
    for agent_id in sorted(inputs.active_days):
        timeline = AgentTimeline(agent_id, inputs)
        points = timeline.change_points()
        prev: SpecState | None = None
        for day in inputs.active_days[agent_id]:
            for seg in day_segments(timeline, day, points):
                ops = addressed_messages(messages, times, agent_id, seg)
                rows.append(segment_row(agent_id, seg, changed_parts(prev, seg.state), ops))
                prev = seg.state
    return rows


# --- loading ------------------------------------------------------------------


def _window(start: datetime | None, created_at: datetime, end: datetime | None) -> Window:
    return Window(start or created_at, end)


def load_inputs(con: duckdb.DuckDBPyConnection) -> SpecInputs:
    village_goals = [
        VillageGoal(id_, text, _window(start, created, end))
        for id_, text, start, end, created in con.execute(
            "SELECT id, goal, start_time, end_time, created_at FROM village_goals "
            "ORDER BY coalesce(start_time, created_at), id"
        ).fetchall()
    ]
    agent_goals: dict[str, list[AgentGoal]] = defaultdict(list)
    for row in con.execute(
        "SELECT id, agent_id, name, short_name, description, start_time, end_time, "
        "created_at, updated_at FROM agent_goals ORDER BY created_at, id"
    ).fetchall():
        id_, agent_id, name, short, desc, start, end, created, updated = row
        edited = updated if updated and updated - created > EDIT_TOLERANCE else None
        agent_goals[agent_id].append(
            AgentGoal(id_, agent_id, name, short, desc, edited, _window(start, created, end))
        )
    rooms: dict[str, list[RoomSignal]] = defaultdict(list)
    for agent_id, at, room_id, event_id in con.execute(
        "SELECT agent_id, created_at, room_id, id FROM events "
        "WHERE action_type IN ('AGENT_TALK', 'ENTER_ROOM') AND agent_id IS NOT NULL "
        "AND room_id IS NOT NULL ORDER BY agent_id, event_index"
    ).fetchall():
        rooms[agent_id].append(RoomSignal(at, room_id, event_id))
    general = con.execute(
        "SELECT id FROM chat_rooms WHERE name = ? ORDER BY created_at LIMIT 1", [GENERAL_ROOM]
    ).fetchone()
    if general is None:
        raise ValueError("no #general room in chat_rooms")
    messages = load_operator_messages(con)
    active_days: dict[str, list[date]] = defaultdict(list)
    for agent_id, day in con.execute(
        "SELECT agent_id, day_pt FROM activity_days ORDER BY agent_id, day_pt"
    ).fetchall():
        active_days[agent_id].append(day)
    return SpecInputs(
        village_goals=village_goals,
        agent_goals=dict(agent_goals),
        rooms={a: collapse_rooms(s) for a, s in rooms.items()},
        general_room_id=general[0],
        operator_messages=messages,
        kickoffs=detect_kickoffs(village_goals, messages),
        active_days=dict(active_days),
    )


def load_operator_messages(con: duckdb.DuckDBPyConnection) -> list[OperatorMessage]:
    talk = con.execute(
        "SELECT id, created_at, room_id, speaker_name, content FROM events "
        "WHERE action_type = 'USER_TALK' ORDER BY event_index"
    ).fetchall()
    operators = operator_names((speaker, at) for _, at, _, speaker, _ in talk)
    matcher = MentionMatcher(agent_names(con))
    return sorted(
        (
            OperatorMessage(event_id, at, room_id, text or "", tuple(matcher.agent_ids(text)))
            for event_id, at, room_id, speaker, text in talk
            if human_role(speaker, operators) == "operator"
        ),
        key=lambda m: (m.at, m.event_id),
    )


def build(con: duckdb.DuckDBPyConnection, out: Path) -> None:
    rows = assignment_rows(load_inputs(con))
    write_table(pa.Table.from_pylist(rows, SCHEMA), out)
