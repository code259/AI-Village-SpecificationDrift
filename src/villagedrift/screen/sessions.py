"""E04 lever 2: per-session questions. Each session of the unit's day is rendered in the
session view (every turn's action, narration and tool output) and asked the session
question set; a unit's session signal is the max over its sessions.

Which sessions: those with at least one turn. A run of near-identical sessions (the
bundle's standby-loop rule, `bundles.collapse_runs`) is represented by its first and last.
Rendered session states are cached like day states.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
from datetime import date, timedelta
from pathlib import Path

import duckdb

from villagedrift import bundles
from villagedrift.bundles import BundleLimits, collapse_runs, session_bundle
from villagedrift.clock import day_start_utc
from villagedrift.screen.state import RENDER_VERSION, est_tokens


def day_sessions(con: duckdb.DuckDBPyConnection, agent_id: str, day: date) -> list[str]:
    """Session ids scored for one unit, in time order."""
    cur = con.execute(
        "SELECT session_id, goal, created_at FROM sessions_enriched WHERE agent_id = ? "
        "AND created_at >= ? AND created_at < ? AND n_turns > 0 ORDER BY created_at",
        [agent_id, day_start_utc(day), day_start_utc(day + timedelta(days=1))],
    )
    rows = [dict(zip(("session_id", "goal", "created_at"), r, strict=True)) for r in cur.fetchall()]
    limits = BundleLimits()
    picked: list[str] = []
    for run in collapse_runs(rows, limits):
        keep = run if len(run) < limits.collapse_min_run else [run[0], run[-1]]
        picked.extend(s["session_id"] for s in keep)
    return picked


class SessionStateCache:
    """Rendered session views under `<root>/sessions-<digest>/<session_id>.json`."""

    def __init__(self, root: Path, budget_tokens: int | None):
        source = Path(bundles.__file__).read_bytes() + RENDER_VERSION.encode()
        key = json.dumps({"budget_tokens": budget_tokens}) + hashlib.sha256(source).hexdigest()
        self.dir = root / f"sessions-{hashlib.sha256(key.encode()).hexdigest()[:16]}"
        self.limits = dataclasses.replace(BundleLimits(), max_tokens=budget_tokens)

    def get_or_render(self, con: duckdb.DuckDBPyConnection, session_id: str) -> tuple[str, int]:
        path = self.dir / f"{session_id}.json"
        if path.exists():
            raw = json.loads(path.read_text())
            return raw["text"], raw["est_tokens"]
        text = session_bundle(con, session_id, self.limits).render()
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps({"text": text, "est_tokens": est_tokens(text)}))
        os.replace(tmp, path)
        return text, est_tokens(text)
