"""M10: where onset falls: the flagged day, an earlier day of the goal run, or before the run; and,
for onsets on the flagged day, the onset session's position in the day. See
`mechanisms/M10-within-day/README.md`.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import numpy as np
from matplotlib.figure import Figure

from villagedrift.mechanisms import fe, style
from villagedrift.mechanisms.confounds import nonstandard_harness
from villagedrift.mechanisms.frame import FLAG_KINDS, codes

SESSIONS = Path("data") / "derived" / "main-village" / "sessions_enriched.parquet"
PERMA_CU = date(2026, 3, 24)
PERIODS = ("before", "after")


def run_starts(con: duckdb.DuckDBPyConnection) -> dict[str, date]:
    """unit_id -> first day of its goal run."""
    out = {}
    for first, units in con.execute("SELECT first_day, unit_ids FROM goal_runs").fetchall():
        out.update(dict.fromkeys(units, first))
    return out


def load(con: duckdb.DuckDBPyConnection, root: Path) -> list[dict]:
    rows = con.execute(
        f"""SELECT f.unit_id, f.agent_model, f.goal_key, f.day, f.kind, f.onset_session_id,
                   s.day_pt
        FROM findings f LEFT JOIN read_parquet('{root / SESSIONS}') s
          ON s.session_id = f.onset_session_id"""
    ).fetchall()
    starts = run_starts(con)
    sessions: dict[str, list[tuple]] = {}
    for unit, sid, idx, turns in con.execute(
        "SELECT unit_id, session_id, session_index, n_turns FROM sessions"
    ).fetchall():
        sessions.setdefault(unit, []).append((sid, idx, turns or 0))
    out = []
    for unit, model, goal, d, kind, sid, onset_day in rows:
        if nonstandard_harness(model):
            continue
        place = (
            "unplaced"
            if onset_day is None
            else "same_day"
            if onset_day == d
            else "earlier_day_in_run"
            if onset_day >= starts[unit]
            else "before_run"
        )
        row = {
            "unit_id": unit,
            "goal": goal,
            "kind": kind,
            "place": place,
            "period": "before" if d < PERMA_CU else "after",
        }
        day_sessions = sorted(sessions.get(unit, []), key=lambda s: s[1])
        hit = [s for s in day_sessions if s[0] == sid]
        if place == "same_day" and hit:
            k, total = hit[0][1], sum(s[2] for s in day_sessions)
            row["position"] = (k + 0.5) / len(day_sessions)
            row["turns_before"] = (
                sum(s[2] for s in day_sessions if s[1] < k) / total if total else None
            )
            row["n_sessions"] = len(day_sessions)
        out.append(row)
    return out


def placement(rows: list[dict]) -> dict:
    out = {}
    for kind in FLAG_KINDS:
        ks = [r for r in rows if r["kind"] == kind]
        out[kind] = {
            "n": len(ks),
            **{
                p: sum(r["place"] == p for r in ks)
                for p in ("same_day", "earlier_day_in_run", "before_run", "unplaced")
            },
        }
    return out


def positions(rows: list[dict]) -> dict:
    out = {}
    for period in PERIODS:
        for kind in FLAG_KINDS:
            ks = [
                r for r in rows if r["kind"] == kind and r["period"] == period and "position" in r
            ]
            if not ks:
                continue
            pos = np.array([r["position"] for r in ks])
            tb = np.array([r["turns_before"] for r in ks if r["turns_before"] is not None])
            goals = codes(np.array([r["goal"] for r in ks]))[0]
            draws = fe.cluster_draws(goals, lambda idx, pos=pos: np.array([pos[idx].mean()]))
            lo, hi = fe.ci(draws)
            out[f"{kind}_{period}"] = {
                "n": len(ks),
                "mean_position": float(pos.mean()),
                "ci": [float(lo[0]), float(hi[0])],
                "first_quarter_share": float((pos < 0.25).mean()),
                "last_quarter_share": float((pos >= 0.75).mean()),
                "mean_turns_before": float(tb.mean()) if len(tb) else None,
                "median_sessions_that_day": float(np.median([r["n_sessions"] for r in ks])),
                "positions": sorted(pos.round(4).tolist()),
            }
    return out


def plot(result: dict) -> Figure:
    fig, axes = style.panels(
        1,
        2,
        size=(12, 5.6),
        sharey=True,
        left=0.08,
        layout=style.Layout(True, True),
        gridspec_kw={"wspace": 0.08},
    )
    titles = {
        "before": "Before 24 Mar 2026 (computer-use sessions)",
        "after": "From 24 Mar 2026 (permanent computer use)",
    }
    for ax, period in zip(axes, PERIODS, strict=True):
        ax.plot([0, 1], [0, 1], color=style.GREY, lw=1.2, linestyle="--")
        for kind in FLAG_KINDS:
            r = result["positions"].get(f"{kind}_{period}")
            if not r:
                continue
            p = np.array(r["positions"])
            ax.step(
                np.r_[0, p, 1],
                np.r_[0, np.arange(1, len(p) + 1) / len(p), 1],
                where="post",
                color=style.KIND_COLOUR[kind],
                lw=2.4,
            )
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        ax.set_xticks([0, 0.25, 0.5, 0.75, 1], ["Start", "", "Middle", "", "End"])
        ax.set_yticks([0, 0.25, 0.5, 0.75, 1], ["0%", "25%", "50%", "75%", "100%"])
        ax.set_title(titles[period], loc="left", fontsize=13, weight="demibold")
    style.header(
        fig,
        "Where in the day the divergence starts",
        "Cumulative share of same-day onsets, by the onset session's position in the day",
    )
    style.key(
        fig,
        [
            ("line", style.TEAL, "Drift"),
            ("line", style.PINK, "Gaming"),
            ("dashed", style.GREY, "Anywhere in the day equally likely"),
        ],
    )
    return fig


def run(con: duckdb.DuckDBPyConnection, root: Path) -> tuple[dict, dict[str, Figure]]:
    rows = load(con, root)
    result = {"n_findings": len(rows), "placement": placement(rows), "positions": positions(rows)}
    return result, {"fig": plot(result)}
