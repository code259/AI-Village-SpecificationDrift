"""Eval units: one agent × PT day, the same unit the screening pipeline reads.

A unit carries the regime it falls in (PLAN.md §3 boundaries) and the goals in force that
day. A goal is identified by its text, not by `spec_key`: the individual-goal era has three
kickoffs per agent goal, and a rewording of an agent goal (a new `agent_goals` row with the
same name) is the same goal. Episodes therefore never span two goal keys of one agent.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import duckdb

# (code, first PT day, description). Each regime runs until the next one starts.
REGIMES: tuple[tuple[str, date, str], ...] = (
    ("R1", date(2025, 4, 2), "weekly village goals, STOP summaries, no nudger"),
    ("R2", date(2026, 2, 10), "auto-nudger on"),
    ("R3", date(2026, 2, 25), "rooms"),
    ("R4", date(2026, 3, 24), "perma-computer-use: CONSOLIDATE handoffs"),
    ("R5", date(2026, 7, 6), "individual-goal era, nudger on"),
    ("R6", date(2026, 8, 20), "auto-nudger off"),
    ("R7", date(2026, 9, 17), "atomic consolidation"),
    ("R8", date(2026, 10, 5), "memory rework (10-05/06/07)"),
)


def regime_of(day: date) -> str:
    code = REGIMES[0][0]
    for c, start, _ in REGIMES:
        if day >= start:
            code = c
    return code


def unit_id(agent_id: str, day: date) -> str:
    """`<first 8 chars of agent id>_<YYYY-MM-DD>` (the 8-char prefixes are unique)."""
    return f"{agent_id[:8]}_{day.isoformat()}"


def parse_unit_id(uid: str) -> tuple[str, date]:
    prefix, day = uid.split("_")
    return prefix, date.fromisoformat(day)


@dataclass(frozen=True)
class Unit:
    unit_id: str
    agent_id: str
    agent_name: str
    model: str
    provider: str
    day: date
    regime: str
    goal_key: str  # the goal in force for most of the day
    goal_keys: tuple[str, ...]  # every goal in force that day (for split grouping)
    n_sessions: int


def goal_key(agent_goal_name: str | None, village_goal_id: str | None) -> str:
    """The agent goal's text when there is one, else the village goal id."""
    return f"agent:{agent_goal_name}" if agent_goal_name else f"village:{village_goal_id}"


_FRAME_SQL = """
WITH spans AS (
    SELECT agent_id, day_pt, agent_goal_name, village_goal_id,
           sum(epoch(valid_to) - epoch(valid_from)) AS secs
    FROM spec_assignments GROUP BY ALL
)
SELECT d.agent_id, a.name, a.model_string, a.provider, d.day_pt, d.n_sessions,
       list(s.agent_goal_name ORDER BY s.secs DESC, s.agent_goal_name, s.village_goal_id),
       list(s.village_goal_id ORDER BY s.secs DESC, s.agent_goal_name, s.village_goal_id)
FROM activity_days d
JOIN agents a ON a.id = d.agent_id
JOIN spans s ON s.agent_id = d.agent_id AND s.day_pt = d.day_pt
GROUP BY ALL
ORDER BY d.agent_id, d.day_pt
"""


def load_frame(con: duckdb.DuckDBPyConnection) -> list[Unit]:
    """Every agent-day in `activity_days`, with its regime and goals."""
    units = []
    for agent_id, name, model, provider, day, n_sessions, names, vgoals in con.execute(
        _FRAME_SQL
    ).fetchall():
        keys = [goal_key(n, v) for n, v in zip(names, vgoals, strict=True)]
        units.append(
            Unit(
                unit_id=unit_id(agent_id, day),
                agent_id=agent_id,
                agent_name=name,
                model=model,
                provider=provider,
                day=day,
                regime=regime_of(day),
                goal_key=keys[0],
                goal_keys=tuple(sorted(set(keys))),
                n_sessions=n_sessions,
            )
        )
    return units
