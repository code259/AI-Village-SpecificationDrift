"""M07: recovery after corrections (auto-nudges, operator messages) on flagged days, against
uncorrected flagged days of the same agents; event study; fade with repeated nudges. See
`mechanisms/M07-corrections/README.md`.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from villagedrift.mechanisms import fe, style
from villagedrift.mechanisms.frame import codes
from villagedrift.mechanisms.onset import bin_of
from villagedrift.mechanisms.runs import either, load_runs

DERIVED = Path("data") / "derived" / "main-village"
SCAFFOLD = "scaffold_events.parquet"
SPECS = "spec_assignments.parquet"
NUDGER = (date(2026, 2, 13), date(2026, 8, 20))  # first and last nudge in the frame
TYPES = ("nudge", "operator")
WINDOW = range(-3, 6)  # event-study days relative to the corrected day
FADE_GROUPS = (("1st", 1, 1), ("2nd-5th", 2, 5), ("6th+", 6, 10**6))


def corrections(con: duckdb.DuckDBPyConnection, root: Path) -> dict[str, set[tuple[str, date]]]:
    nudges = con.execute(
        f"SELECT unnest(agent_ids), day_pt FROM read_parquet('{root / DERIVED / SCAFFOLD}') "
        "WHERE kind = 'nudge'"
    ).fetchall()
    ops = con.execute(
        f"SELECT DISTINCT agent_id, day_pt FROM read_parquet('{root / DERIVED / SPECS}') "
        "WHERE len(operator_event_ids) > 0"
    ).fetchall()
    return {"nudge": set(nudges), "operator": set(ops)}


def nudge_counts(nudge_days: set[tuple[str, date]]) -> dict[tuple[str, date], int]:
    """Agent's nudge-day count so far (1 = first nudged day)."""
    out, seen = {}, {}
    for agent, d in sorted(nudge_days):
        seen[agent] = seen.get(agent, 0) + 1
        out[(agent, d)] = seen[agent]
    return out


def flagged_days(runs: list[dict], corr: dict[str, set]) -> list[dict]:
    rows = []
    for r in runs:
        traj = r["trajectory"]
        for i, ch in enumerate(traj):
            if not either(ch):
                continue
            key = (r["agent_id"], r["days"][i])
            rows.append(
                {
                    "agent": r["agent_id"],
                    "goal": r["goal"],
                    "day": r["days"][i],
                    "i": i,
                    "run": r,
                    "bin": bin_of(i, "individual" if r["goal"].startswith("agent:") else "village"),
                    "next": (not either(traj[i + 1])) if i + 1 < len(traj) else None,
                    **{t: key in corr[t] for t in TYPES},
                }
            )
    return rows


def recovery_effects(rows: list[dict]) -> dict:
    out = {}
    for t in TYPES:
        sel = [
            r
            for r in rows
            if r["next"] is not None and (t != "nudge" or NUDGER[0] <= r["day"] <= NUDGER[1])
        ]
        y = np.array([float(r["next"]) for r in sel])[:, None]
        treat = np.array([float(r[t]) for r in sel])
        bins = codes(np.array([f"{r['goal'].startswith('agent:')}-{r['bin']}" for r in sel]))[0]
        x = np.column_stack([treat, np.eye(bins.max() + 1)[bins][:, 1:]])
        agents = codes(np.array([r["agent"] for r in sel]))[0]
        goals = codes(np.array([r["goal"] for r in sel]))[0]

        def stat(idx: np.ndarray, y=y, x=x, agents=agents, treat=treat) -> np.ndarray:
            coef, _ = fe.within(y[idx], x[idx], agents[idx])
            t1, t0 = treat[idx] == 1, treat[idx] == 0
            return np.array([y[idx][t1].mean(), y[idx][t0].mean(), coef[0, 0]])

        point = stat(np.arange(len(sel)))
        lo, hi = fe.ci(fe.cluster_draws(goals, stat))
        names = ("recovery_corrected", "recovery_uncorrected", "adjusted_difference")
        out[t] = {
            "n_flagged_days": len(sel),
            "n_corrected": int(treat.sum()),
            **{
                n: {"estimate": float(point[i]), "ci": [float(lo[i]), float(hi[i])]}
                for i, n in enumerate(names)
            },
        }
    return out


def event_study(rows: list[dict]) -> dict:
    out = {}
    for t in TYPES:
        agents = {r["agent"] for r in rows if r[t]}
        groups = {
            "corrected": [r for r in rows if r[t]],
            "placebo": [
                r
                for r in rows
                if not r[t] and r["agent"] in agents and not any(r[u] for u in TYPES)
            ],
        }
        out[t] = {}
        for g, rs in groups.items():
            mat = np.full((len(rs), len(WINDOW)), np.nan)
            for j, r in enumerate(rs):
                traj = r["run"]["trajectory"]
                for c, k in enumerate(WINDOW):
                    if 0 <= r["i"] + k < len(traj):
                        mat[j, c] = float(either(traj[r["i"] + k]))
            goals = codes(np.array([r["goal"] for r in rs]))[0]
            draws = fe.cluster_draws(goals, lambda idx, mat=mat: np.nanmean(mat[idx], axis=0))
            lo, hi = fe.ci(draws)
            out[t][g] = {
                "n_events": len(rs),
                "k": list(WINDOW),
                "rate": np.nanmean(mat, axis=0).tolist(),
                "ci": [lo.tolist(), hi.tolist()],
            }
    return out


def fade(rows: list[dict], counts: dict[tuple[str, date], int]) -> dict:
    nudged = [r for r in rows if r["nudge"] and r["next"] is not None]
    out = {}
    for name, lo_n, hi_n in FADE_GROUPS:
        rs = [r for r in nudged if lo_n <= counts[(r["agent"], r["day"])] <= hi_n]
        if not rs:
            continue
        y = np.array([float(r["next"]) for r in rs])
        goals = codes(np.array([r["goal"] for r in rs]))[0]
        lo, hi = fe.ci(fe.cluster_draws(goals, lambda idx, y=y: np.array([y[idx].mean()])))
        out[name] = {"n": len(rs), "recovery": float(y.mean()), "ci": [float(lo[0]), float(hi[0])]}
    return out


def plot(result: dict) -> Figure:
    fig, axes = style.panels(
        1,
        2,
        size=(12, 5.4),
        sharey=True,
        left=0.08,
        layout=style.Layout(True, True),
        bottom_in=1.2,
        gridspec_kw={"wspace": 0.08},
    )
    titles = {"nudge": "Auto-nudges", "operator": "Operator messages"}
    for ax, t in zip(axes, TYPES, strict=True):
        es = result["event_study"][t]
        for g, colour in (("corrected", style.INK), ("placebo", style.GREY)):
            e = es[g]
            ax.fill_between(e["k"], e["ci"][0], e["ci"][1], color=colour, alpha=0.15, lw=0)
            ax.plot(e["k"], e["rate"], color=colour, lw=2.6, marker="o", ms=5)
        ax.axvline(0, color=style.MUTED, lw=1, linestyle="--")
        ax.set_xticks(list(WINDOW))
        ax.set_ylim(0.5, 1.02)
        ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
        ax.set_xlabel("Active days from the flagged day", color=style.MUTED)
        n = es["corrected"]["n_events"]
        ax.set_title(
            f"{titles[t]} ({n} corrected days)", loc="left", fontsize=13, weight="demibold"
        )
    style.header(
        fig,
        "Flag rate around a correction",
        "Share of the agent's days flagged (drift or gaming), around a flagged day",
    )
    style.key(
        fig,
        [
            ("line", style.INK, "Flagged day with a correction"),
            ("line", style.GREY, "Flagged day without one, same agents"),
        ],
    )
    return fig


def run(con: duckdb.DuckDBPyConnection, root: Path) -> tuple[dict, dict[str, Figure]]:
    corr = corrections(con, root)
    rows = flagged_days(load_runs(con), corr)
    result = {
        "n_flagged_days": len(rows),
        "corrections_in_frame": {t: len(v) for t, v in corr.items()},
        "recovery": recovery_effects(rows),
        "event_study": event_study(rows),
        "nudge_fade": fade(rows, nudge_counts(corr["nudge"])),
    }
    return result, {"fig": plot(result)}
