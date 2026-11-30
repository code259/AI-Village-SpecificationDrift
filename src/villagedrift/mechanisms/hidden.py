"""T09: findings whose evidence is only in raw actions, and gaming claims contradicted by actions,
by model release date. Measures what the labeller cited, not what recaps contained. See
`mechanisms/T09-hidden-in-recaps/README.md`.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from villagedrift.census.trajectories import SUPPORT_ROLES
from villagedrift.mechanisms import fe, style
from villagedrift.mechanisms.confounds import nonstandard_harness
from villagedrift.mechanisms.frame import Frame, codes, lineages
from villagedrift.mechanisms.generations import (
    _date_axis,
    _slope_line,
    release_dates,
    to_years,
)

ACTIVITY = Path("data") / "derived" / "main-village" / "activity_days.parquet"
WINDOW_START = date(2026, 3, 24)  # perma-computer-use: one self-report channel from here
RAW = frozenset({"computer_use_turns", "claude_code_messages"})
SELF = frozenset({"chat_messages", "agent_memories", "memory_diffs", "sessions_enriched"})
MEASURES = ("raw_only", "claim_contradicted")
MIN_FINDINGS = 10  # per model and measure, to plot
YMAX = {"raw_only": 0.3, "claim_contradicted": 1.0}


def classify(evidence: list[dict]) -> dict[str, bool | None]:
    support = [e for e in evidence if e["role"] in SUPPORT_ROLES]
    raw_only = bool(support) and all(e["table"] in RAW for e in support)
    claimed = any(e["role"] == "claim" and e["table"] in SELF for e in support)
    contradicted = any(e["role"] == "contradiction" and e["table"] in RAW for e in support)
    return {
        "raw_only": raw_only if support else None,
        "claim_contradicted": claimed and contradicted,
    }


def load(con: duckdb.DuckDBPyConnection) -> list[dict]:
    rows = con.execute(
        "SELECT unit_id, agent_model, goal_key, day, kind, evidence FROM findings WHERE day >= ?",
        [WINDOW_START],
    ).fetchall()
    out = []
    for unit, model, goal, d, kind, evidence in rows:
        if nonstandard_harness(model):
            continue
        out.append(
            {
                "unit_id": unit,
                "model": model,
                "goal": goal,
                "day": d,
                "kind": kind,
                **classify(evidence),
            }
        )
    return out


def no_turn_models(con: duckdb.DuckDBPyConnection, root: Path) -> list[str]:
    rows = con.execute(
        f"""SELECT a.agent_model FROM agent_days a
        JOIN read_parquet('{root / ACTIVITY}') x ON x.agent_id = a.agent_id AND x.day_pt = a.day
        WHERE a.day >= ? GROUP BY 1 HAVING sum(x.n_turns) = 0""",
        [WINDOW_START],
    ).fetchall()
    return sorted(r[0] for r in rows)


def analyse(findings: list[dict], released: dict[str, date]) -> dict:
    out = {}
    for m in MEASURES:
        rows = [
            f for f in findings if f[m] is not None and (m == "raw_only" or f["kind"] == "gaming")
        ]
        y = np.array([float(f[m]) for f in rows])[:, None]
        x = np.array([to_years(released[f["model"]]) for f in rows])[:, None]
        weeks = codes(np.array([str(np.datetime64(f["day"], "W")) for f in rows]))[0]
        goals = codes(np.array([f["goal"] for f in rows]))[0]

        def stat(idx: np.ndarray, y=y, x=x, weeks=weeks) -> np.ndarray:
            return fe.within(y[idx], x[idx], weeks[idx])[0][0]

        point = stat(np.arange(len(rows)))
        lo, hi = fe.ci(fe.cluster_draws(goals, stat))
        per_model = {}
        for model in sorted({f["model"] for f in rows}):
            vals = [f[m] for f in rows if f["model"] == model]
            per_model[model] = {
                "n": len(vals),
                "share": sum(vals) / len(vals),
                "release_date": released[model].isoformat(),
            }
        out[m] = {
            "n_findings": len(rows),
            "share": float(y.mean()),
            "slope_per_year_week_fe": {
                "estimate": float(point[0]),
                "ci": [float(lo[0]), float(hi[0])],
            },
            "models": per_model,
        }
    return out


def plot(result: dict) -> Figure:
    info = lineages()
    fig, axes = style.panels(
        1,
        2,
        size=(12, 5.6),
        left=0.08,
        layout=style.Layout(True, False),
        gridspec_kw={"wspace": 0.18},
    )
    titles = {
        "raw_only": "Evidence only in raw actions (all findings)",
        "claim_contradicted": "Recap claim contradicted by actions (gaming)",
    }
    colours = {"raw_only": style.INK, "claim_contradicted": style.PINK}
    for ax, m in zip(axes, MEASURES, strict=True):
        r = result[m]
        pts = [
            (date.fromisoformat(v["release_date"]), v["share"], v["n"], k)
            for k, v in r["models"].items()
            if v["n"] >= MIN_FINDINGS
        ]
        for d, s, n, k in pts:
            ax.scatter(d, s, s=12 + n * 1.5, color=colours[m], alpha=0.8, lw=0, zorder=3)
            if m == "claim_contradicted" and n >= 3 * MIN_FINDINGS:
                ax.annotate(
                    info[k].label if k in info else k,
                    (d, s),
                    xytext=(5, 4),
                    textcoords="offset points",
                    fontsize=9,
                    color=style.MUTED,
                )
        x = np.array([to_years(d) for d, *_ in pts])
        y = np.array([s for _, s, *_ in pts])
        w = np.array([n for *_, n, _ in pts], dtype=float)
        s = r["slope_per_year_week_fe"]
        _slope_line(ax, s["estimate"], s["ci"], x, y, w, colours[m])
        ax.set_ylim(0, YMAX[m])
        ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
        _date_axis(ax)
        ax.set_title(titles[m], loc="left", fontsize=13, weight="demibold", color=colours[m])
    style.header(
        fig,
        "How often the evidence sits only in the agent's actions",
        "Share of findings per model, by model release date (from 24 Mar 2026)",
    )
    return fig


def run(fr: Frame, con: duckdb.DuckDBPyConnection, root: Path) -> tuple[dict, dict[str, Figure]]:
    released = release_dates(fr.standard_harness())
    result = {
        "window_start": WINDOW_START.isoformat(),
        **analyse(load(con), released),
        "models_without_turns": no_turn_models(con, root),
    }
    return result, {"fig": plot(result)}
