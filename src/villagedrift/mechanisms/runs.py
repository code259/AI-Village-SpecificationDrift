"""Goal runs as dicts (with agent id and day list) and helpers shared by the mechanism analyses."""

from __future__ import annotations

import re
from datetime import date

import duckdb

from villagedrift.mechanisms.confounds import nonstandard_harness
from villagedrift.mechanisms.onset import FLAGGED, day_of

WORD = re.compile(r"[a-z][a-z\-']{2,}")
STOP = frozenset(
    """the and for with that this from into than then they them their there were
was are has have had its not but all any each per when while which what who whom whose will
would should could can may might also only more most such other over under after before until
about agent agents""".split()
)


def load_runs(con: duckdb.DuckDBPyConnection) -> list[dict]:
    rows = con.execute(
        "SELECT run_id, agent_id, agent_model, goal_key, first_day, last_day, trajectory, unit_ids "
        "FROM goal_runs ORDER BY agent_id, first_day"
    ).fetchall()
    out = []
    for run_id, agent, model, goal, first, last, trajectory, units in rows:
        if nonstandard_harness(model):
            continue
        out.append(
            {
                "run_id": run_id,
                "agent_id": agent,
                "model": model,
                "goal": goal,
                "first_day": first,
                "last_day": last,
                "trajectory": trajectory,
                "units": list(units),
                "days": [day_of(u) for u in units],
            }
        )
    return out


def flagged(ch: str, kind: str) -> bool:
    return ch in FLAGGED[kind]


def either(ch: str) -> bool:
    return flagged(ch, "drift") or flagged(ch, "gaming")


def tokens(text: str | None) -> frozenset[str]:
    return frozenset(w for w in WORD.findall((text or "").lower()) if w not in STOP)


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    return len(a & b) / len(a | b) if a or b else 0.0


def week(d: date) -> str:
    return str(d.isocalendar()[:2])
