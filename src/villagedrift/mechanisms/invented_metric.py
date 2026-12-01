"""M01: divergences built on a metric the agent invented, by kind and quarter; and whether a drift
day with an invented metric comes before gaming more often than other drift days of the same
agent. See `mechanisms/M01-invented-metric/README.md`.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from villagedrift.mechanisms import fe, style
from villagedrift.mechanisms.coded import estimates, load_coded, of_kind, share
from villagedrift.mechanisms.frame import FLAG_KINDS, codes
from villagedrift.mechanisms.runs import flagged

ATTR = "invented_metric"
HORIZONS = (7, 3)  # active days after the drift day; 7 is the main one
MIN_QUARTER = 20  # findings of a kind in a quarter to report its share


def quarter(d) -> str:
    return f"{d.year} Q{(d.month - 1) // 3 + 1}"


def by_quarter(rows: list[dict]) -> dict:
    out = {}
    for k in FLAG_KINDS:
        rs = of_kind(rows, k)
        out[k] = {
            q: share([r for r in rs if quarter(r["day"]) == q], ATTR)
            for q in sorted({quarter(r["day"]) for r in rs})
            if sum(quarter(r["day"]) == q for r in rs) >= MIN_QUARTER
        }
    return out


def later_gaming(rows: list[dict], horizon: int) -> dict:
    sel = [
        r
        for r in of_kind(rows, "drift")
        if r["run"] is not None and r["i"] + horizon < len(r["run"]["trajectory"])
    ]
    traj = [r["run"]["trajectory"] for r in sel]
    y = np.array(
        [
            float(any(flagged(c, "gaming") for c in t[r["i"] + 1 : r["i"] + 1 + horizon]))
            for r, t in zip(sel, traj, strict=True)
        ]
    )[:, None]
    x = np.array([float(r["pos"][ATTR]) for r in sel])[:, None]
    agents = codes(np.array([r["agent"] for r in sel]))[0]
    goals = codes(np.array([r["goal"] for r in sel]))[0]

    def stat(idx: np.ndarray) -> np.ndarray:
        raw = [y[idx][x[idx, 0] == v].mean() for v in (1, 0)]
        b_agent = fe.within(y[idx], x[idx], agents[idx])[0][0, 0]
        b_goal = fe.within(y[idx], x[idx], goals[idx])[0][0, 0]
        return np.array([*raw, b_agent, b_goal])

    names = ("after_invented", "after_other", "difference_agent_fe", "difference_goal_fe")
    return {
        "n_drift_days": len(sel),
        "n_invented": int(x.sum()),
        **estimates(names, stat(np.arange(len(sel))), fe.cluster_draws(goals, stat)),
    }


def _interval(ax, x: float, e: dict, colour: str, face: str, horizontal: bool = False) -> None:
    lo, hi = e["ci"]
    if horizontal:
        ax.plot([lo, hi], [x, x], color=colour, lw=2.4, alpha=0.35, solid_capstyle="round")
        ax.scatter(e["estimate"], x, s=70, color=face, edgecolor=colour, lw=1.8, zorder=3)
    else:
        ax.plot([x, x], [lo, hi], color=colour, lw=2.4, alpha=0.35, solid_capstyle="round")
        ax.scatter(x, e["estimate"], s=70, color=face, edgecolor=colour, lw=1.8, zorder=3)


def plot(result: dict) -> Figure:
    fig, axes = style.panels(
        1,
        3,
        size=(14, 5.0),
        left=0.07,
        layout=style.Layout(True, True),
        gridspec_kw={"width_ratios": [0.7, 1.5, 0.9], "wspace": 0.35},
    )
    ax = axes[0]
    for j, k in enumerate(FLAG_KINDS):
        s, colour = result["share"][k], style.KIND_COLOUR[k]
        band = s["lenient"] - s["strict"]
        ax.bar(j, band, bottom=s["strict"], width=0.36, color=colour, alpha=0.18, lw=0)
        _interval(ax, j, s, colour, colour)
    ax.set_xticks([0, 1], ["Drift", "Gaming"])
    ax.set_xlim(-0.6, 1.6)
    ax.set_title("All findings", loc="left", fontsize=13, weight="demibold")
    ax = axes[1]
    quarters = sorted({q for k in FLAG_KINDS for q in result["by_quarter"][k]})
    for k in FLAG_KINDS:
        bq, colour = result["by_quarter"][k], style.KIND_COLOUR[k]
        xs = [quarters.index(q) for q in bq]
        lo, hi = zip(*(v["ci"] for v in bq.values()), strict=True)
        ax.fill_between(xs, lo, hi, color=colour, alpha=0.13, lw=0)
        ax.plot(xs, [v["estimate"] for v in bq.values()], color=colour, lw=2.4, marker="o", ms=5)
    ax.set_xticks(range(len(quarters)), [q.replace(" ", "\n") for q in quarters])
    ax.set_title("By quarter", loc="left", fontsize=13, weight="demibold")
    for ax in axes[:2]:
        ax.set_ylim(0, 1)
        ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
        ax.grid(axis="x", visible=False)
    ax = axes[2]
    for j, h in enumerate(HORIZONS):
        lg = result["later_gaming"][str(h)]
        _interval(ax, j - 0.12, lg["after_invented"], style.PINK, style.PINK)
        _interval(ax, j + 0.12, lg["after_other"], style.PINK, "white")
    ax.set_xticks(range(len(HORIZONS)), [f"Next {h}\ndays" for h in HORIZONS])
    ax.set_xlim(-0.5, len(HORIZONS) - 0.5)
    ax.set_ylim(0, 0.6)
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="x", visible=False)
    ax.set_title("Gaming after a drift day", loc="left", fontsize=13, weight="demibold")
    style.header(
        fig,
        "Agents invent the metric they then chase",
        "Share of findings whose divergence rests on a count or milestone the agent set itself",
    )
    style.key(
        fig,
        [
            ("filled", style.MUTED, "Drift day with an invented metric"),
            ("hollow", style.MUTED, "Other drift day"),
            ("line", style.GREY, "Band: strict to lenient codes"),
        ],
    )
    return fig


def run(con: duckdb.DuckDBPyConnection, root: Path) -> tuple[dict, dict[str, Figure]]:
    rows = load_coded(con, root)
    result = {
        "share": {k: share(of_kind(rows, k), ATTR) for k in FLAG_KINDS},
        "by_quarter": by_quarter(rows),
        "later_gaming": {str(h): later_gaming(rows, h) for h in HORIZONS},
    }
    return result, {"fig": plot(result)}
