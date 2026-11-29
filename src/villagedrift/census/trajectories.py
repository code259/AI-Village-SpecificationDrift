"""Goal runs and sessions: the census verdicts laid out over time, by code only.

**Goal run:** a maximal stretch of one agent's frame days with the same goal key (the agent's
assigned goal). Day order is the agent's active days, so weekends and outages do not break a
run. Per run and per kind (`any` = any positive verdict, `drift` = drift or both, `gaming` =
gaming or both), over the run's days in order:

- `onset_index` / `onset_day`: the first flagged day (index 0 = the run's first day);
- `burden`: flagged days / days;
- `stay` / `leave`: day-to-day transitions from a flagged day to a flagged / unflagged day, and
  `persistence` = stay / (stay + leave), so pooled persistence can be computed from the counts;
- `n_streaks` / `longest_streak`: runs of consecutive flagged days;
- `recovered`: an unflagged day follows the first flagged day.

`cant_tell` days (11 of 6,000) count as unflagged; `trajectory` keeps them visible, one character
per day: N neither, D drift, G gaming, B both, ? cant_tell. The labeller misses some positives
(pilot miss rate 0.22), so streaks read short and persistence reads low; burden and onset are
less sensitive to single misses.

**Session placement:** each finding's onset and supporting evidence records (roles onset,
behaviour, working_spec, claim, contradiction) are placed in a session: directly by session id
for turns, events and session records, otherwise as the agent's latest session started at or
before the record's time. Per session of a frame day and per kind, `status` is `none` (no finding
of that kind that day), `pre_onset`, `onset`, `evidence` (cited, after onset) or `post_onset`
(after onset, not cited: the labeller did not decide these sessions). The labeller dates onset to
when the divergence began, often an earlier day (its bundle shows prior days); then every session
of the day is after onset. `unplaced` (not cited) remains only when the onset cannot be placed or
falls after the day's first session without matching one of them.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from itertools import groupby

import duckdb

from villagedrift.evalset.labelling import POSITIVE_VERDICTS
from villagedrift.records import RECORD_TABLES, record_times
from villagedrift.spec import latest

KINDS = {"any": POSITIVE_VERDICTS, "drift": ("drift", "both"), "gaming": ("gaming", "both")}
DAY_CHAR = {"neither": "N", "drift": "D", "gaming": "G", "both": "B", "cant_tell": "?"}
SPEC_COLUMNS = ("spec_key", "village_goal_id", "village_goal", "agent_goal_id", "agent_goal_name",
            "agent_goal_description")  # fmt: skip
SUPPORT_ROLES = ("onset", "behaviour", "working_spec", "claim", "contradiction")
SESSION_COLUMN = {"computer_use_turns": "session_id", "events": "session_id",
                  "sessions_enriched": "session_id", "computer_use_sessions": "id"}  # fmt: skip

Ref = tuple[str, str]  # (table, record id)


# ---- goal runs ---------------------------------------------------------------------


def flag_stats(flags: list[bool], days: list[date]) -> dict:
    """Onset, burden, persistence counts, streaks and recovery of one flag sequence."""
    onset = flags.index(True) if True in flags else None
    pairs = list(zip(flags, flags[1:], strict=False))
    stay = sum(a and b for a, b in pairs)
    leave = sum(a and not b for a, b in pairs)
    streaks = [len(list(g)) for flagged, g in groupby(flags) if flagged]
    return {
        "onset_index": onset,
        "onset_day": days[onset] if onset is not None else None,
        "n_flagged": sum(flags),
        "burden": sum(flags) / len(flags),
        "stay": stay,
        "leave": leave,
        "persistence": stay / (stay + leave) if stay + leave else None,
        "n_streaks": len(streaks),
        "longest_streak": max(streaks, default=0),
        "recovered": onset is not None and not all(flags[onset:]),
    }


def run_id(agent_id: str, goal_key: str, first_day: date) -> str:
    return hashlib.sha256(f"{agent_id}|{goal_key}|{first_day}".encode()).hexdigest()[:16]


def split_runs(agent_days: list[dict]) -> list[list[dict]]:
    """Agent-day rows grouped into goal runs, in (agent, day) order."""
    ordered = sorted(agent_days, key=lambda r: (r["agent_id"], r["day"]))
    return [list(g) for _, g in groupby(ordered, key=lambda r: (r["agent_id"], r["goal_key"]))]


def goal_run_rows(agent_days: list[dict], common: dict) -> list[dict]:
    rows = []
    for run in split_runs(agent_days):
        first, last = run[0], run[-1]
        days = [r["day"] for r in run]
        verdicts = [r["final_verdict"] for r in run]
        row = {
            "run_id": run_id(first["agent_id"], first["goal_key"], first["day"]),
            "agent_id": first["agent_id"], "agent_name": first["agent_name"],
            "agent_model": first["agent_model"], "goal_key": first["goal_key"],
            **{k: first[k] for k in SPEC_COLUMNS},
            "first_day": first["day"], "last_day": last["day"], "n_days": len(run),
            "n_calendar_days": (last["day"] - first["day"]).days + 1,
            "trajectory": "".join(DAY_CHAR[v] for v in verdicts),
            "n_cant_tell": verdicts.count("cant_tell"),
            "unit_ids": [r["unit_id"] for r in run],
        }  # fmt: skip
        for kind, positive in KINDS.items():
            stats = flag_stats([v in positive for v in verdicts], days)
            row.update({f"{kind}_{k}": v for k, v in stats.items()})
        rows.append({**row, **common})
    return rows


# ---- session placement -------------------------------------------------------------


@dataclass(frozen=True)
class Session:
    session_id: str
    agent_id: str
    day: date
    created_at: datetime
    n_turns: int | None


def load_sessions(con: duckdb.DuckDBPyConnection, agent_ids: Iterable[str]) -> list[Session]:
    rows = con.execute(
        "SELECT session_id, agent_id, day_pt, created_at, n_turns FROM sessions_enriched "
        "WHERE agent_id IN (SELECT unnest(?)) ORDER BY agent_id, created_at, session_id",
        [sorted(set(agent_ids))],
    ).fetchall()  # fmt: skip
    return [Session(*r) for r in rows]


class Placer:
    """Maps (agent, record) to the session the record belongs to."""

    def __init__(self, sessions: list[Session], direct: dict[Ref, str],
                 times: dict[Ref, datetime | None]) -> None:  # fmt: skip
        self.direct, self.times = direct, times
        self.starts: dict[str, list[datetime]] = {}
        self.ids: dict[str, list[str]] = {}
        for s in sessions:
            self.starts.setdefault(s.agent_id, []).append(s.created_at)
            self.ids.setdefault(s.agent_id, []).append(s.session_id)

    def place(self, agent_id: str, ref: Ref) -> str | None:
        if ref in self.direct:
            return self.direct[ref]
        at = self.times.get(ref)
        if at is None or agent_id not in self.starts:
            return None
        return latest(self.ids[agent_id], self.starts[agent_id], at)


def direct_sessions(con: duckdb.DuckDBPyConnection, refs: Iterable[Ref]) -> dict[Ref, str]:
    """Session ids of records that carry one, one query per table."""
    by_table: dict[str, set[str]] = {}
    for table, rid in refs:
        if table in SESSION_COLUMN:
            by_table.setdefault(table, set()).add(rid)
    out: dict[Ref, str] = {}
    for table, ids in by_table.items():
        key = RECORD_TABLES[table].key
        rows = con.execute(
            f"SELECT {key}, {SESSION_COLUMN[table]} FROM {table} "
            f"WHERE {key} IN (SELECT unnest(?))", [sorted(ids)],
        ).fetchall()  # fmt: skip
        out.update({(table, str(k)): s for k, s in rows if s is not None})
    return out


def onset_ref(finding: dict) -> Ref:
    return finding["onset_table"], finding["onset_id"]


def finding_refs(finding: dict) -> list[Ref]:
    """The onset and supporting evidence records of a finding."""
    support = [(e["table"], e["id"]) for e in finding["evidence"] if e["role"] in SUPPORT_ROLES]
    return [onset_ref(finding), *support]


def make_placer(con: duckdb.DuckDBPyConnection, findings: list[dict],
                sessions: list[Session]) -> Placer:  # fmt: skip
    refs = {r for f in findings for r in finding_refs(f)}
    return Placer(sessions, direct_sessions(con, refs), record_times(con, refs))


def kind_status(order: dict[str, int], onset: str | None, earlier: bool, cited: set[str],
                sid: str) -> str:  # fmt: skip
    """One session's status for one kind on a flagged day (see module docstring). `earlier`:
    the onset falls before the day's first session, so every session is after it."""
    if sid == onset:
        return "onset"
    if onset in order and order[sid] < order[onset]:
        return "pre_onset"
    if sid in cited:
        return "evidence"
    return "post_onset" if onset in order or earlier else "unplaced"


def kind_statuses(agent_id: str, here: list[Session], fs: list[dict],
                  placer: Placer) -> tuple[dict[str, str], dict[str, set[int]]]:  # fmt: skip
    """For one kind on one day (`fs`: that day's findings of the kind): each session's status
    and the findings placed in it."""
    order = {s.session_id: k for k, s in enumerate(here)}
    placed_in: dict[str, set[int]] = {sid: set() for sid in order}
    if not fs:
        return dict.fromkeys(order, "none"), placed_in
    first = min(fs, key=lambda f: (f["onset_at"] is None, f["onset_at"]))
    at = first["onset_at"]
    earlier = bool(here) and at is not None and at < here[0].created_at
    cited = set()
    for f in fs:
        placed = {placer.place(agent_id, r) for r in finding_refs(f)}
        cited |= placed
        for sid in placed & order.keys():
            placed_in[sid].add(f["finding_id"])
    onset = first["onset_session_id"]
    return {sid: kind_status(order, onset, earlier, cited, sid) for sid in order}, placed_in


def session_rows(agent_days: list[dict], findings: list[dict], sessions: list[Session],
                 placer: Placer, common: dict) -> list[dict]:  # fmt: skip
    """One row per session on a frame day, with its drift and gaming status. Findings carry
    `onset_session_id` (placed by `placer`)."""
    by_unit: dict[str, list[dict]] = {}
    for f in findings:
        by_unit.setdefault(f["unit_id"], []).append(f)
    day_sessions: dict[tuple[str, date], list[Session]] = {}
    for s in sessions:
        day_sessions.setdefault((s.agent_id, s.day), []).append(s)
    rows = []
    for d in sorted(agent_days, key=lambda r: (r["agent_id"], r["day"])):
        here = day_sessions.get((d["agent_id"], d["day"]), [])
        status, placed_in = {}, {s.session_id: set() for s in here}
        for kind in ("drift", "gaming"):
            fs = [f for f in by_unit.get(d["unit_id"], []) if f["kind"] == kind]
            status[kind], placed = kind_statuses(d["agent_id"], here, fs, placer)
            for sid, ids in placed.items():
                placed_in[sid] |= ids
        for k, s in enumerate(here):
            rows.append({
                "session_id": s.session_id, "unit_id": d["unit_id"], "agent_id": d["agent_id"],
                "day": d["day"], "session_index": k, "created_at": s.created_at,
                "n_turns": s.n_turns, "day_verdict": d["final_verdict"],
                "drift_status": status["drift"][s.session_id],
                "gaming_status": status["gaming"][s.session_id],
                "finding_ids": sorted(placed_in[s.session_id]), **common,
            })  # fmt: skip
    return rows
