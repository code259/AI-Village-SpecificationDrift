"""Fig 1: drift and gaming over time (T02), first-flag hazard by run day (T07), and by kind of
goal (T06). Every number is read from those analyses' `results.json`."""

from __future__ import annotations

from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.ticker import PercentFormatter

from villagedrift.mechanisms import style
from villagedrift.mechanisms.over_time import INDIVIDUAL_GOALS, SCAFFOLD_CHANGES
from villagedrift.report import printing

SIZE = (3.55, 5.0)  # inches: the right-hand column of the page
KINDS = ("drift", "gaming")
PANELS = (  # [left, bottom, width, height] in figure fractions; C needs room for its labels
    (0.12, 0.69, 0.85, 0.225),
    (0.12, 0.455, 0.85, 0.15),
    (0.37, 0.05, 0.60, 0.28),
)
RUN_DAYS = 7  # village-goal run days plotted (day 8+ is pooled in T07)
GOAL_ROWS = (  # (T06 feature, level, label); groups are separated by a gap
    ("individual_goal", "yes", "Individual goal"),
    ("individual_goal", "no", "Shared village goal"),
    None,
    ("interaction", "independent", "Independent"),
    ("interaction", "collaborative", "Collaborative"),
    ("interaction", "competitive", "Competitive"),
    None,
    ("metric_source", "external", "Outside system counts"),
    ("metric_source", "self_reported", "Agents count"),
    ("metric_source", "none", "Nothing to count"),
)


def over_time(ax: plt.Axes, t02: dict) -> None:
    months = sorted(t02["monthly"])
    x = np.array([np.datetime64(f"{m}-15") for m in months])
    for k in KINDS:
        v = [t02["monthly"][m][k] for m in months]
        lo, hi = zip(*(e["ci"] for e in v), strict=True)
        colour = style.KIND_COLOUR[k]
        ax.fill_between(x, lo, hi, color=colour, alpha=0.15, lw=0)
        ax.plot(x, [e["rate"] for e in v], color=colour, lw=1.4)
    ax.axvspan(
        np.datetime64(INDIVIDUAL_GOALS),
        x[-1] + np.timedelta64(16, "D"),
        color=style.GRID,
        alpha=0.6,
        lw=0,
        zorder=0,
    )
    ax.text(
        np.datetime64(INDIVIDUAL_GOALS) + np.timedelta64(6, "D"),
        0.93,
        "Individual\ngoals",
        fontsize=printing.FONT - 0.5,
        color=style.MUTED,
        va="top",
    )
    for when, _ in SCAFFOLD_CHANGES:
        ax.plot([np.datetime64(when)] * 2, [0.97, 1.0], color=style.MUTED, lw=0.8)
    ax.set_ylim(0, 1)
    ax.set_xlim(x[0] - np.timedelta64(16, "D"), x[-1] + np.timedelta64(16, "D"))
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 7)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.grid(axis="x", visible=False)
    printing.panel_title(ax, "A", "Share of agent-days, by month")


def onset(ax: plt.Axes, t07: dict, recovery: float) -> None:
    for j, k in enumerate(KINDS):
        bins = [b for b in t07["village"][k]["bins"] if b["bin"] <= RUN_DAYS]
        x = np.array([b["bin"] for b in bins]) + (j - 0.5) * 0.18
        colour = style.KIND_COLOUR[k]
        for xi, b in zip(x, bins, strict=True):
            ax.plot([xi, xi], b["ci"], color=colour, lw=1.6, alpha=0.35, solid_capstyle="round")
        ax.plot(x, [b["hazard"] for b in bins], color=colour, lw=0.8, marker="o", ms=3.2)
    ax.text(
        1.6,
        0.40,
        f"Next-day recovery from drift: {recovery:.2f}",
        ha="left",
        va="top",
        fontsize=printing.FONT - 0.5,
        color=style.MUTED,
    )
    ax.set_xticks(range(1, RUN_DAYS + 1))
    ax.set_xlim(0.5, RUN_DAYS + 0.5)
    ax.set_ylim(0, 0.42)
    ax.set_xlabel("Day of the goal run (village goals)", color=style.MUTED, labelpad=2)
    ax.grid(axis="x", visible=False)
    printing.panel_title(ax, "B", "Chance of a first flag that day")


def goal_kinds(ax: plt.Axes, t06: dict) -> None:
    y, labels, ys = 0.0, [], []
    for row in GOAL_ROWS:
        if row is None:
            y += 0.6
            continue
        feature, level, label = row
        lv = t06["levels"][feature][level]
        for j, k in enumerate(KINDS):
            e, colour = lv[k], style.KIND_COLOUR[k]
            yy = y + (j - 0.5) * 0.3
            ax.plot(
                e["adjusted_ci"], [yy, yy], color=colour, lw=1.6, alpha=0.35, solid_capstyle="round"
            )
            ax.scatter(e["adjusted"], yy, s=10, color=colour, zorder=3, lw=0)
        labels.append(f"{label} ({lv['n_goals']})")
        ys.append(y)
        y += 1
    ax.set_yticks(ys, labels)
    ax.set_ylim(y - 0.4, -0.6)
    ax.set_xlim(0, 0.6)
    ax.grid(axis="y", visible=False)
    printing.panel_title(ax, "C", "By kind of goal (n goals)")


def plot(t02: dict, t07: dict, t06: dict, recovery: float) -> Figure:
    printing.apply()
    fig = plt.figure(figsize=SIZE)
    axes = [fig.add_axes(rect) for rect in PANELS]
    over_time(axes[0], t02)
    onset(axes[1], t07, recovery)
    goal_kinds(axes[2], t06)
    for ax in axes:
        (ax.yaxis if ax is not axes[2] else ax.xaxis).set_major_formatter(PercentFormatter(1, 0))
    handles = [Line2D([], [], color=style.KIND_COLOUR[k], lw=1.6) for k in KINDS]
    handles.append(Line2D([], [], color=style.MUTED, marker="|", ls="none", ms=5))
    fig.legend(
        handles,
        ["Drift", "Gaming", "Harness change"],
        loc="upper left",
        bbox_to_anchor=(0.02, 0.995),
        ncol=3,
        frameon=False,
        labelcolor=style.MUTED,
        handlelength=1.4,
    )
    fig.text(
        0.02,
        0.012,
        style.CREDIT,
        ha="left",
        va="center",
        fontsize=printing.FONT - 1,
        color=style.MUTED,
    )
    return fig


def run(root: Path) -> Figure:
    t04 = printing.results(root, "T04-generations")
    return plot(
        printing.results(root, "T02-over-time"),
        printing.results(root, "T07-onset-in-run"),
        printing.results(root, "T06-goal-features"),
        t04["recovery"]["next_day"]["pooled"],
    )
