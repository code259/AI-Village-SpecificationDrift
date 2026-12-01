"""M02: contraction (doing less) vs expansion among drift findings: share, by model release date,
after operator messages, persistence, and inside vs outside the auto-nudger period. See
`mechanisms/M02-doing-less/README.md`.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import duckdb
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from villagedrift.mechanisms import fe, style
from villagedrift.mechanisms.coded import estimates, load_coded, of_kind, share
from villagedrift.mechanisms.corrections import NUDGER, corrections
from villagedrift.mechanisms.frame import codes, load_frame
from villagedrift.mechanisms.generations import _date_axis, _slope_line, release_dates, to_years
from villagedrift.mechanisms.onset import bin_of
from villagedrift.mechanisms.runs import flagged

ATTR = "direction"
OPERATOR_LAG = 3  # calendar days before the drift day that still count as "after a message"
MIN_MODEL = 10  # drift findings for a model to be plotted


def _contraction(rows: list[dict]) -> np.ndarray:
    return np.array([float(r["pos"][ATTR]) for r in rows])[:, None]


def generations(rows: list[dict], released: dict[str, date]) -> dict:
    y = _contraction(rows)
    x = np.array([to_years(released[r["model"]]) for r in rows])[:, None]
    goals = codes(np.array([r["goal"] for r in rows]))[0]

    def stat(idx: np.ndarray) -> np.ndarray:
        xc = np.column_stack([x[idx], np.ones(len(idx))])
        raw = np.linalg.lstsq(xc, y[idx], rcond=None)[0][0, 0]
        return np.array([raw, fe.within(y[idx], x[idx], goals[idx])[0][0, 0]])

    per_model = {}
    for m in sorted({r["model"] for r in rows}):
        sel = np.array([r["model"] == m for r in rows])
        per_model[m] = {
            "released": str(released[m]),
            "n": int(sel.sum()),
            "share": float(y[sel].mean()),
        }
    names = ("slope_per_year", "slope_per_year_goal_fe")
    return {
        **estimates(names, stat(np.arange(len(rows))), fe.cluster_draws(goals, stat)),
        "models": per_model,
    }


def after_operator(rows: list[dict], ops: set[tuple[str, date]]) -> dict:
    x = np.array(
        [
            float(
                any(
                    (r["agent"], r["day"] - timedelta(days=k)) in ops
                    for k in range(OPERATOR_LAG + 1)
                )
            )
            for r in rows
        ]
    )[:, None]
    y = _contraction(rows)
    agents = codes(np.array([r["agent"] for r in rows]))[0]
    goals = codes(np.array([r["goal"] for r in rows]))[0]

    def stat(idx: np.ndarray) -> np.ndarray:
        raw = [y[idx][x[idx, 0] == v].mean() for v in (1, 0)]
        return np.array([*raw, fe.within(y[idx], x[idx], agents[idx])[0][0, 0]])

    names = ("after_message", "no_message", "difference_agent_fe")
    return {
        "n_after_message": int(x.sum()),
        **estimates(names, stat(np.arange(len(rows))), fe.cluster_draws(goals, stat)),
    }


def persistence(rows: list[dict]) -> dict:
    sel = [
        r
        for r in rows
        if r["run"] is not None
        and r["i"] + 1 < len(r["run"]["trajectory"])
        and r["code"][ATTR] != "unclear"
    ]
    y = np.array([float(flagged(r["run"]["trajectory"][r["i"] + 1], "drift")) for r in sel])
    contraction = np.array([float(r["pos"][ATTR]) for r in sel])
    kind = ["individual" if r["goal"].startswith("agent:") else "village" for r in sel]
    bins = codes(np.array([f"{k}-{bin_of(r['i'], k)}" for r, k in zip(sel, kind, strict=True)]))[0]
    x = np.column_stack([contraction, np.eye(bins.max() + 1)[bins][:, 1:]])
    agents = codes(np.array([r["agent"] for r in sel]))[0]
    goals = codes(np.array([r["goal"] for r in sel]))[0]

    def stat(idx: np.ndarray) -> np.ndarray:
        raw = [y[idx][contraction[idx] == v].mean() for v in (1, 0)]
        return np.array([*raw, fe.within(y[idx, None], x[idx], agents[idx])[0][0, 0]])

    names = ("contraction", "expansion", "difference_agent_fe")
    return {
        "n": len(sel),
        **estimates(names, stat(np.arange(len(sel))), fe.cluster_draws(goals, stat)),
    }


def nudger_check(rows: list[dict]) -> dict:
    inside = [r for r in rows if NUDGER[0] <= r["day"] <= NUDGER[1]]
    outside = [r for r in rows if not NUDGER[0] <= r["day"] <= NUDGER[1]]
    return {"inside": share(inside, ATTR), "outside": share(outside, ATTR)}


def plot(result: dict) -> Figure:
    fig, axes = style.panels(
        1,
        2,
        size=(13, 5.2),
        left=0.07,
        layout=style.Layout(True, True),
        gridspec_kw={"width_ratios": [1.9, 1], "wspace": 0.25},
    )
    ax = axes[0]
    g = result["generations"]
    ms = [m for m in g["models"].values() if m["n"] >= MIN_MODEL]
    dates = np.array([np.datetime64(m["released"]) for m in ms])
    shares = np.array([m["share"] for m in ms])
    n = np.array([m["n"] for m in ms], dtype=float)
    ax.scatter(dates, shares, s=n * 1.6, color=style.TEAL, alpha=0.55, edgecolor="white", lw=0.8)
    x = (dates - np.datetime64("2025-01-01")).astype(float) / 365.25
    s = g["slope_per_year"]
    _slope_line(ax, s["estimate"], s["ci"], x, shares, n, style.INK)
    ax.axhline(result["share"]["estimate"], color=style.MUTED, lw=1, linestyle=":")
    _date_axis(ax)
    ax.set_ylim(-0.04, 0.85)
    ax.set_title("By model, against release date", loc="left", fontsize=13, weight="demibold")
    ax = axes[1]
    p = result["persistence"]
    for j, (key, face) in enumerate((("contraction", style.TEAL), ("expansion", "white"))):
        e = p[key]
        ax.plot([j, j], e["ci"], color=style.TEAL, lw=2.4, alpha=0.35, solid_capstyle="round")
        ax.scatter(j, e["estimate"], s=70, color=face, edgecolor=style.TEAL, lw=1.8, zorder=3)
    ax.set_xticks([0, 1], ["Doing less", "Doing other"])
    ax.set_xlim(-0.6, 1.6)
    ax.set_ylim(0.5, 1)
    ax.set_title("Still drifting the next day", loc="left", fontsize=13, weight="demibold")
    for ax in axes:
        ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    axes[1].grid(axis="x", visible=False)
    style.header(
        fig,
        "Drift toward doing less",
        "Share of drift findings where the agent waits, holds or stops instead of acting",
    )
    style.key(
        fig,
        [
            ("filled", style.TEAL, "Model (size = drift findings)"),
            ("line", style.INK, "Trend over release date (95% CI)"),
            ("dashed", style.MUTED, "All drift findings"),
        ],
    )
    return fig


def run(con: duckdb.DuckDBPyConnection, root: Path) -> tuple[dict, dict[str, Figure]]:
    rows = of_kind(load_coded(con, root), "drift")
    released = release_dates(load_frame(con, root).standard_harness())
    result = {
        "share": share(rows, ATTR),
        "generations": generations(rows, released),
        "after_operator": after_operator(rows, corrections(con, root)["operator"]),
        "persistence": persistence(rows),
        "nudger_period": nudger_check(rows),
    }
    return result, {"fig": plot(result)}
