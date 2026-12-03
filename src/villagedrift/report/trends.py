"""Fig 1, laid out as one figure: drift and gaming over time (T02), first-flag chance by run day
(T07), what came before the first drift onset (M03), and rates by kind of goal (T06). Every
number is read from those analyses' `results.json`."""

from __future__ import annotations

from dataclasses import dataclass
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

INK = printing.INK
SIZE = (3.6, 6.4)  # inches: the right-hand column of the page
MARGIN = 0.015  # figure fraction: left edge of every panel title and row label
KINDS = ("drift", "gaming")
RUN_DAYS = 7  # village-goal run days plotted (day 8+ is pooled in T07)
GOAL_ROWS = (  # (T06 feature, level, label); None is a gap between groups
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
PERIODS = (("before_2026_03_24", "Before 24 Mar 2026"), ("after_2026_03_24", "From 24 Mar 2026"))
ONSET_PARTS = (  # (M03 composition keys, label, colour): blocked onsets in drift teal shades
    (("blocker, substitute", "blocker, both"), "Blocker,\nother work", "#13786E"),
    (("blocker, escalate",), "Blocker,\nasked for help", "#4CC2B5"),
    (("blocker, neither", "blocker, unclear"), "Blocker,\nneither", "#A9E2DB"),
    (("no blocker", "blocker unclear"), "No\nblocker", "#EEF2F2"),
)


@dataclass(frozen=True)
class Panel:
    letter: str
    title: str
    left: float  # figure fraction
    width: float  # figure fraction
    top: float  # inches below the figure's top edge
    height: float  # inches


WIDE, LABELLED = 0.13, 0.40  # axes left edge: panels with short tick labels / with row labels
TITLE_GAP = 0.14  # inches between a panel's title and its axes
PANELS = (
    Panel("A", "Percentage of agent days flagged by month", WIDE, 0.85, 0.5, 1.07),
    Panel("B", "Chance of first flag (drift/gaming) by day of goal run", WIDE, 0.85, 2.17, 0.76),
    Panel("C", "Precursor events to first drift", LABELLED, 0.55, 3.56, 0.63),
    Panel("D", "Specification drift and gaming by goal type", LABELLED, 0.57, 4.79, 1.45),
)


def panel_axes(fig: Figure, p: Panel) -> plt.Axes:
    height = SIZE[1]
    bottom = 1 - (p.top + p.height) / height
    ax = fig.add_axes((p.left, bottom, p.width, p.height / height))
    top = 1 - (p.top - TITLE_GAP) / height
    fig.text(MARGIN, top, p.letter, fontsize=printing.FONT + 1.5, weight="bold", va="bottom")
    fig.text(
        MARGIN + 0.05, top, p.title, fontsize=printing.FONT + 1, weight="demibold", va="bottom"
    )
    return ax


def interval(ax: plt.Axes, x, lo, hi, colour: str, horizontal: bool = False) -> None:
    pts = ([lo, hi], [x, x]) if horizontal else ([x, x], [lo, hi])
    ax.plot(*pts, color=colour, lw=1.8, alpha=0.35, solid_capstyle="round")


def over_time(ax: plt.Axes, t02: dict) -> None:
    months = sorted(t02["monthly"])
    x = np.array([np.datetime64(f"{m}-15") for m in months])
    end = x[-1] + np.timedelta64(16, "D")
    ax.axvspan(np.datetime64(INDIVIDUAL_GOALS), end, color=style.GRID, alpha=0.7, lw=0, zorder=0)
    ax.text(
        np.datetime64(INDIVIDUAL_GOALS) + np.timedelta64(7, "D"),
        0.82,
        "Individual\ngoals",
        fontsize=printing.FONT - 0.5,
        va="top",
    )
    for k in KINDS:
        v = [t02["monthly"][m][k] for m in months]
        lo, hi = zip(*(e["ci"] for e in v), strict=True)
        colour = style.KIND_COLOUR[k]
        ax.fill_between(x, lo, hi, color=colour, alpha=0.14, lw=0)
        ax.plot(x, [e["rate"] for e in v], color=colour, lw=1.5)
    for when, _ in SCAFFOLD_CHANGES:
        ax.plot([np.datetime64(when)] * 2, [0.86, 0.9], color=INK, lw=0.7)
    ax.set_ylim(0, 0.9)
    ax.set_xlim(x[0] - np.timedelta64(16, "D"), end)
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 7)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.yaxis.set_major_formatter(PercentFormatter(1, 0))
    ax.grid(axis="x", visible=False)


def onset(ax: plt.Axes, t07: dict) -> None:
    for j, k in enumerate(KINDS):
        bins = [b for b in t07["village"][k]["bins"] if b["bin"] <= RUN_DAYS]
        x = np.array([b["bin"] for b in bins]) + (j - 0.5) * 0.2
        colour = style.KIND_COLOUR[k]
        for xi, b in zip(x, bins, strict=True):
            interval(ax, xi, *b["ci"], colour)
        ax.plot(x, [b["hazard"] for b in bins], color=colour, lw=0.9, marker="o", ms=3.4)
    ax.set_xticks(
        range(1, RUN_DAYS + 1), [f"Day {d}" if d == 1 else str(d) for d in range(1, RUN_DAYS + 1)]
    )
    ax.set_xlim(0.5, RUN_DAYS + 0.5)
    ax.set_ylim(0, 0.42)
    ax.yaxis.set_major_formatter(PercentFormatter(1, 0))
    ax.grid(axis="x", visible=False)


def before_onset(ax: plt.Axes, m03: dict) -> None:
    """Stacked shares per period; segments labelled directly above the first bar."""
    for y, (key, _) in enumerate(PERIODS):
        comp = m03["composition"][key]
        left = 0.0
        for keys, label, colour in ONSET_PARTS:
            share = sum(comp[k] for k in keys) / comp["n"]
            ax.barh(y, share, left=left, height=0.62, color=colour, lw=0)
            if y == 0:
                ax.text(
                    left + share / 2,
                    -0.42,
                    label,
                    ha="center",
                    va="bottom",
                    fontsize=printing.FONT - 0.8,
                    linespacing=1.0,
                )
            left += share
        blocked = sum(comp[k] for keys, *_ in ONSET_PARTS[:3] for k in keys) / comp["n"]
        ax.text(
            blocked + 0.015,
            y,
            f"{blocked:.0%}",
            va="center",
            fontsize=printing.FONT - 0.5,
            weight="demibold",
        )
    ax.set_yticks(
        range(len(PERIODS)), [f"{label} ({m03['composition'][k]['n']})" for k, label in PERIODS]
    )
    ax.set_ylim(len(PERIODS) - 0.45, -1.15)
    ax.set_xlim(0, 1)
    ax.set_xticks([0, 0.25, 0.5, 0.75, 1])
    ax.xaxis.set_major_formatter(PercentFormatter(1, 0))
    ax.grid(False)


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
            yy = y + (j - 0.5) * 0.32
            interval(ax, yy, *e["adjusted_ci"], colour, horizontal=True)
            ax.scatter(e["adjusted"], yy, s=11, color=colour, zorder=3, lw=0)
        labels.append(f"{label} ({lv['n_goals']})")
        ys.append(y)
        y += 1
    ax.set_yticks(ys, labels)
    ax.set_ylim(y - 0.4, -0.6)
    ax.set_xlim(0, 0.6)
    ax.xaxis.set_major_formatter(PercentFormatter(1, 0))
    ax.grid(axis="y", visible=False)


def plot(t02: dict, t07: dict, m03: dict, t06: dict) -> Figure:
    printing.apply()
    fig = plt.figure(figsize=SIZE)
    a, b, c, d = (panel_axes(fig, p) for p in PANELS)
    over_time(a, t02)
    onset(b, t07)
    before_onset(c, m03)
    goal_kinds(d, t06)
    for ax in (c, d):  # row labels start at the shared left margin
        ax.tick_params(axis="y", pad=2)
    handles = [Line2D([], [], color=style.KIND_COLOUR[k], lw=1.8) for k in KINDS]
    handles.append(Line2D([], [], color=INK, marker="|", ls="none", ms=5))
    fig.legend(
        handles,
        ["Drift", "Gaming", "Harness change"],
        loc="upper left",
        bbox_to_anchor=(MARGIN - 0.01, 1.0),
        borderaxespad=0,  # legend text starts at the figure's top edge (aligns with the page text)
        borderpad=0,
        ncol=3,
        frameon=False,
        handlelength=1.5,
        columnspacing=1.4,
    )
    return fig


def run(root: Path) -> Figure:
    return plot(
        printing.results(root, "T02-over-time"),
        printing.results(root, "T07-onset-in-run"),
        printing.results(root, "M03-fallbacks"),
        printing.results(root, "T06-goal-features"),
    )
