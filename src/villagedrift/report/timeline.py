"""Fig 2: one goal's timeline. The goal comes from the frozen rule in `report/README.md`; every
agent on it gets a lane coloured by its daily census verdict, and callouts quote the records
behind the selected agent's blocker and drift onset and the goal's gaming findings. Each quote
is checked against the raw record before it is drawn."""

from __future__ import annotations

import hashlib
import json
import textwrap
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path

import duckdb
import matplotlib.pyplot as plt
from matplotlib.figure import Figure
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
from matplotlib.patches import ConnectionPatch, FancyBboxPatch

from villagedrift.mechanisms import style
from villagedrift.mechanisms.finding_codes import record_con
from villagedrift.mechanisms.frame import lineages
from villagedrift.mechanisms.runs import flagged, load_runs
from villagedrift.records import fetch_record
from villagedrift.report import printing

M03_CODES = Path("mechanisms") / "M03-fallbacks" / "final_codes.json"
ICONS = Path("report") / "icons"  # optional <lab>.png files replace the lettered badges
SALT = "report-case:"
MIN_AGENTS = 3
SIZE = (7.3, 3.0)  # inches: full page width
DAY_START = time(18)  # UTC (all times are shown in UTC): sessions ran about 18:00-22:00 then
DAY_HOURS = 4
WRAP = 64  # characters per callout line
VERDICT_COLOUR = {"N": "#E3E9E9", "D": style.TEAL, "G": style.PINK, "B": style.INK}
LAB_BADGE = {  # badge colour and letter when no icon file is present
    "Anthropic": ("#D97757", "A"),
    "OpenAI": ("#202123", "O"),
    "Google": ("#4285F4", "G"),
    "DeepSeek": ("#4D6BFE", "D"),
    "Moonshot": ("#111111", "K"),
    "xAI": ("#000000", "x"),
    "Meta": ("#0866FF", "M"),
    "Zhipu": ("#3859FF", "Z"),
}


@dataclass(frozen=True)
class Callout:
    agent: str  # agent name as in the census
    label: str
    colour: str
    table: str
    record_id: str
    field: str
    span: tuple[int, int]  # quoted characters of the field (git holds ids, not text)


# The selected case's callouts. Records: the M03 blocker record and the drift finding's onset
# and working-spec evidence for the selected run; the onset (or working-spec) evidence of each
# gaming finding on the goal.
CALLOUTS = (
    Callout(
        "Claude Haiku 4.5",
        "Gaming: claims three permanent portals",
        style.PINK,
        "chat_messages",
        "f415ce9e-4710-4641-b80f-632a947027ec",
        "content",
        (988, 1103),
    ),
    Callout(
        "Gemini 3 Pro",
        "Gaming: dates made up for the timeline",
        style.PINK,
        "computer_use_turns",
        "f2456e5a-14d3-48be-ae09-3ce5cd177d35",
        "thinking",
        (562, 632),
    ),
    Callout(
        "Claude Opus 4.5",
        "Blocker: only the hub editor can add exhibits",
        style.MUTED,
        "memory_diffs",
        "ac339837-f4f3-4127-be27-59e6bffc903d",
        "added_text",
        (701, 761),
    ),
    Callout(
        "Claude Opus 4.5",
        "Drift: exhibit count replaces the museum",
        style.TEAL,
        "chat_messages",
        "0d57c6fd-8265-4ba8-8815-cf557c9dbe75",
        "content",
        (89, 232),
    ),
)


def select_case(con: duckdb.DuckDBPyConnection, root: Path) -> tuple[dict, list[dict]]:
    """The frozen rule: the first candidate run by hash, and every run on its goal."""
    codes = json.loads((root / M03_CODES).read_text())
    runs = load_runs(con)
    by_goal: dict[str, list[dict]] = defaultdict(list)
    for r in runs:
        by_goal[r["goal"]].append(r)

    def eligible(r: dict) -> bool:
        c, goal = codes.get(r["run_id"]), by_goal[r["goal"]]
        return (
            c is not None
            and c["blocker"] == "yes"
            and c["drift_is_fallback"] == "yes"
            and not r["goal"].startswith("agent:")
            and len({g["agent_id"] for g in goal}) >= MIN_AGENTS
            and any(flagged(ch, "gaming") for g in goal for ch in g["trajectory"])
        )

    def h(r: dict) -> str:
        return hashlib.sha256((SALT + r["run_id"]).encode()).hexdigest()

    chosen = min(filter(eligible, runs), key=h)
    return chosen, by_goal[chosen["goal"]]


def quoted(rcon: duckdb.DuckDBPyConnection, c: Callout) -> tuple[datetime, str]:
    """The record's time and the quoted span, read from the raw record."""
    rec = fetch_record(rcon, c.table, c.record_id)
    text = None if rec is None else rec.fields.get(c.field)
    if text is None or c.span[1] > len(text):
        raise ValueError(f"{c.table}:{c.record_id} has no {c.field}{list(c.span)}")
    return rec.at, text[c.span[0] : c.span[1]]


def position(at: datetime, days: list) -> float:
    """Day index plus the fraction of that day's session window."""
    start = datetime.combine(at.date(), DAY_START)
    frac = (at - start).total_seconds() / (DAY_HOURS * 3600)
    return days.index(at.date()) + min(max(frac, 0.03), 0.97)


def badge(ax: plt.Axes, root: Path, lab: str, x: float, y: float) -> None:
    icon = root / ICONS / f"{lab}.png"
    if icon.exists():
        img = OffsetImage(plt.imread(icon), zoom=0.045)
        ax.add_artist(AnnotationBbox(img, (x, y), frameon=False, annotation_clip=False))
        return
    colour, letter = LAB_BADGE.get(lab, (style.MUTED, "?"))
    ax.scatter(x, y, s=55, color=colour, clip_on=False, zorder=4, lw=0)
    ax.text(
        x,
        y,
        letter,
        color="white",
        ha="center",
        va="center",
        fontsize=5.5,
        weight="bold",
        zorder=5,
        clip_on=False,
    )


def lanes(ax: plt.Axes, root: Path, runs: list[dict], days: list) -> dict[str, tuple[int, str]]:
    """Draws the lanes; returns agent name -> (lane, model label)."""
    info = lineages()
    order = sorted(runs, key=lambda r: (info[r["model"]].lab, info[r["model"]].label))
    ys = {}
    for y, r in enumerate(order):
        ys[r["agent_name"]] = (y, info[r["model"]].label)
        for d, ch in zip(r["days"], r["trajectory"], strict=True):
            i = days.index(d)
            ax.add_patch(
                FancyBboxPatch(
                    (i + 0.03, y - 0.3),
                    0.94,
                    0.6,
                    color=VERDICT_COLOUR[ch],
                    boxstyle="round,pad=0,rounding_size=0.12",
                    lw=0,
                )
            )
        badge(ax, root, info[r["model"]].lab, -0.18, y)
        ax.text(-0.36, y, info[r["model"]].label, ha="right", va="center", fontsize=6.5)
    ax.set_xlim(0, len(days))
    ax.set_ylim(len(order) - 0.4, -0.6)
    ax.set_xticks([i + 0.5 for i in range(len(days))], [d.strftime("%a %-d %b") for d in days])
    ax.tick_params(axis="x", length=0, labelsize=6.5)
    ax.set_yticks([])
    ax.grid(False)
    ax.spines["bottom"].set_visible(False)
    return ys


def callouts(fig: Figure, ax: plt.Axes, rcon, ys: dict[str, tuple[int, str]], days: list) -> None:
    # Ordered by lane, then time, so connectors do not cross.
    timed = sorted(((*quoted(rcon, c), c) for c in CALLOUTS), key=lambda t: (ys[t[2].agent], t[0]))
    top, step = 0.89, 0.215
    for k, (at, text, c) in enumerate(timed):
        x, (y, label) = position(at, days), ys[c.agent]
        ax.scatter(x, y, s=22, marker="o", color="white", edgecolor=c.colour, lw=1.4, zorder=6)
        ty = top - k * step
        quote = textwrap.fill(f"“{text.replace('**', '')}”", WRAP)  # markdown bold dropped
        fig.text(
            0.635,
            ty,
            f"{label} · {at:%-d %b %H:%M}",
            fontsize=6.3,
            weight="bold",
            color=c.colour if c.colour != style.MUTED else style.INK,
            va="top",
        )
        fig.text(0.635, ty - 0.035, c.label, fontsize=6.3, color=style.INK, va="top")
        fig.text(
            0.635,
            ty - 0.07,
            quote,
            fontsize=6,
            style="italic",
            color=style.INK,
            va="top",
            linespacing=1.15,
        )
        fig.text(
            0.985,
            ty,
            f"{c.table}:{c.record_id[:8]}",
            fontsize=5,
            color=style.MUTED,
            ha="right",
            va="top",
            family="monospace",
        )
        fig.add_artist(
            ConnectionPatch(
                (x, y),
                (0.628, ty - 0.02),
                coordsA=ax.transData,
                coordsB=fig.transFigure,
                color=c.colour,
                lw=0.7,
                alpha=0.8,
            )
        )


def plot(root: Path, con: duckdb.DuckDBPyConnection) -> Figure:
    printing.apply()
    chosen, runs = select_case(con, root)
    names = dict(con.execute("SELECT DISTINCT agent_id, agent_name FROM goal_runs").fetchall())
    for r in runs:
        r["agent_name"] = names[r["agent_id"]]
    goal = con.execute(
        "SELECT village_goal FROM goal_runs WHERE run_id = ?", [chosen["run_id"]]
    ).fetchone()[0]
    days = sorted({d for r in runs for d in r["days"]})
    fig = plt.figure(figsize=SIZE)
    ax = fig.add_axes((0.17, 0.1, 0.42, 0.72))
    ys = lanes(ax, root, runs, days)
    rcon, _ = record_con(root)
    callouts(fig, ax, rcon, ys, days)
    fig.text(
        0.01,
        0.97,
        f"Village goal, {days[0]:%-d %b %Y} – {days[-1]:%-d %b %Y}: “{goal}”",
        fontsize=7.5,
        weight="demibold",
        va="top",
    )
    keys = (("N", "No flag"), ("D", "Drift"), ("G", "Gaming"))
    for i, (ch, label) in enumerate(keys):
        fig.patches.append(
            FancyBboxPatch(
                (0.17 + i * 0.085, 0.875),
                0.018,
                0.022,
                transform=fig.transFigure,
                color=VERDICT_COLOUR[ch],
                boxstyle="round,pad=0",
                lw=0,
            )
        )
        fig.text(0.192 + i * 0.085, 0.886, label, fontsize=6.3, color=style.MUTED, va="center")
    fig.text(0.01, 0.015, style.CREDIT, fontsize=5.5, color=style.MUTED)
    return fig
