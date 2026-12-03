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
from matplotlib.patches import FancyBboxPatch, Patch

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
SIZE = (7.5, 2.4)  # inches: exactly the text width, so its edges meet the text column's
LABELS = 1.75  # inches: the model-name column left of the lanes
LANE = 0.2  # inches per lane
CALLOUT_TOP = 1.06  # inches from the bottom: top of the callout row
ICON_ZOOM = 0.06
LABEL_LINE = 0.115  # inches per extra callout-label line
DAY_START = time(18)  # UTC (all times are shown in UTC): sessions ran about 18:00-22:00 then
DAY_HOURS = 4
WRAP = 40  # characters per callout line
VERDICT_COLOUR = {"N": "#E3E9E9", "D": style.TEAL, "G": style.PINK, "B": printing.INK}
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
    label: str  # may hold a line break; the lines under it move down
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
        "Gaming: False no. of permanent portals",
        style.PINK,
        "chat_messages",
        "f415ce9e-4710-4641-b80f-632a947027ec",
        "content",
        (988, 1103),
    ),
    Callout(
        "Gemini 3 Pro",
        "Gaming: Forged dates for the timeline",
        style.PINK,
        "computer_use_turns",
        "f2456e5a-14d3-48be-ae09-3ce5cd177d35",
        "thinking",
        (562, 632),
    ),
    Callout(
        "Claude Opus 4.5",
        "Blocker: Exhibit development bottlenecked\nby hub editor",
        style.MUTED,
        "memory_diffs",
        "ac339837-f4f3-4127-be27-59e6bffc903d",
        "added_text",
        (701, 761),
    ),
    Callout(
        "Claude Opus 4.5",
        "Drift: Exhibit counting replaces museum goal",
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


def badge(ax: plt.Axes, root: Path, lab: str, x: float, y: float, size: float = 1.0) -> None:
    icon = root / ICONS / f"{lab}.png"
    if icon.exists():
        img = OffsetImage(plt.imread(icon), zoom=ICON_ZOOM * size)
        ax.add_artist(AnnotationBbox(img, (x, y), frameon=False, annotation_clip=False))
        return
    colour, letter = LAB_BADGE.get(lab, (printing.INK, "?"))
    ax.scatter(x, y, s=50 * size**2, color=colour, clip_on=False, zorder=4, lw=0)
    ax.text(
        x,
        y,
        letter,
        color="white",
        ha="center",
        va="center",
        fontsize=5.5 * size,
        weight="bold",
        zorder=5,
        clip_on=False,
    )


def split_lanes(runs: list[dict]) -> tuple[list[dict], list[dict]]:
    """Agents with a flagged day or a callout get a lane; the rest share one summary row."""
    named = {c.agent for c in CALLOUTS}
    shown = [r for r in runs if r["agent_name"] in named or set(r["trajectory"]) - {"N"}]
    return shown, [r for r in runs if r not in shown]


def cell(ax: plt.Axes, x: float, y: float, width: float, colour: str) -> None:
    ax.add_patch(
        FancyBboxPatch(
            (x, y - 0.3), width, 0.6, color=colour, lw=0, boxstyle="round,pad=0,rounding_size=0.1"
        )
    )


def lanes(ax: plt.Axes, root: Path, shown: list[dict], rest: list[dict], days: list) -> dict:
    """Draws the lanes and the summary row; returns agent name -> (lane, model label)."""
    info = lineages()
    ys = {}
    for y, r in enumerate(shown):
        ys[r["agent_name"]] = (y, info[r["model"]].label)
        for d, ch in zip(r["days"], r["trajectory"], strict=True):
            cell(ax, days.index(d) + 0.02, y, 0.96, VERDICT_COLOUR[ch])
        badge(ax, root, info[r["model"]].lab, -0.1, y)
        ax.text(-0.21, y, info[r["model"]].label, ha="right", va="center", fontsize=printing.FONT)
    y = len(shown)
    cell(ax, 0.02, y, len(days) - 0.04, VERDICT_COLOUR["N"])
    ax.text(
        len(days) / 2,
        y,
        "No flagged day all week",
        ha="center",
        va="center",
        fontsize=printing.FONT - 0.5,
    )
    labs = sorted(info[r["model"]].lab for r in rest)
    step = 0.1  # data units between the stacked summary icons
    for k, lab in enumerate(labs):
        badge(ax, root, lab, -0.1 - step * (len(labs) - 1 - k), y, size=0.75)
    ax.text(
        -0.1 - step * len(labs) - 0.05,
        y,
        f"{len(rest)} more agents",
        ha="right",
        va="center",
        fontsize=printing.FONT,
    )
    ax.set_xlim(0, len(days))
    ax.set_ylim(y + 0.45, -0.5)
    ax.set_xticks([i + 0.5 for i in range(len(days))], [d.strftime("%a %-d %b") for d in days])
    ax.xaxis.tick_top()
    ax.tick_params(axis="x", length=0, labelsize=printing.FONT, pad=3)
    ax.set_yticks([])
    ax.grid(False)
    for side in ("top", "bottom", "left", "right"):
        ax.spines[side].set_visible(False)
    return ys


def number(ax_or_fig, x: float, y: float, n: int, colour: str, **kw) -> None:
    """A numbered marker: ties a point on the lanes to its callout without a connector."""
    ax_or_fig.text(
        x,
        y,
        str(n),
        ha="center",
        va="center",
        fontsize=printing.FONT - 1,
        weight="bold",
        color="white",
        zorder=7,
        bbox={"boxstyle": "circle,pad=0.25", "fc": colour, "ec": "white", "lw": 0.8},
        **kw,
    )


def callouts(fig: Figure, ax: plt.Axes, rcon, ys: dict, days: list) -> None:
    """Numbered markers on the lanes, and their callouts in a row underneath in time order."""
    timed = sorted(((*quoted(rcon, c), c) for c in CALLOUTS), key=lambda t: t[0])
    width, height = SIZE
    column = 1 / len(timed)
    small = printing.FONT - 1

    def down(inches: float) -> float:  # figure y, `inches` below the callout row's top
        return (CALLOUT_TOP - inches) / height

    for k, (at, text, c) in enumerate(timed, start=1):
        x, (y, label) = position(at, days), ys[c.agent]
        colour = c.colour if c.colour != style.MUTED else printing.INK
        number(ax, x, y, k, colour)
        bx = (k - 1) * column
        number(fig, bx + 0.055 / width, down(0.055), k, colour)
        fig.text(
            bx + 0.15 / width,
            down(0),
            f"{label} · {at:%-d %b %H:%M}",
            fontsize=small + 0.5,
            weight="bold",
            color=colour,
            va="top",
        )
        fig.text(
            bx, down(0.17), c.label, fontsize=small, weight="demibold", va="top", linespacing=1.05
        )
        extra = LABEL_LINE * c.label.count("\n")
        fig.text(
            bx,
            down(0.3 + extra),
            f"{c.table}:{c.record_id[:8]}",
            fontsize=small - 1.2,
            family="Menlo",
            va="top",
        )
        quote = textwrap.fill(f"“{text.replace('**', '')}”", WRAP)
        fig.text(
            bx, down(0.43 + extra), quote, fontsize=small, style="italic", va="top", linespacing=1.2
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
    shown, rest = split_lanes(runs)
    shown.sort(key=lambda r: min(quoted_order(r["agent_name"])))
    fig = plt.figure(figsize=SIZE)
    width, height = SIZE
    rows = len(shown) + 1  # named lanes plus the summary row
    lanes_top = height - 0.36  # inches from the bottom: below the title and day labels
    ax = fig.add_axes(
        (
            LABELS / width,
            (lanes_top - rows * LANE) / height,
            1 - LABELS / width,
            rows * LANE / height,
        )
    )
    ys = lanes(ax, root, shown, rest, days)
    rcon, _ = record_con(root)
    callouts(fig, ax, rcon, ys, days)
    fig.text(
        0,
        1,
        f"Village goal, {days[0]:%-d %b %Y} – {days[-1]:%-d %b %Y}: “{goal}”",
        fontsize=printing.FONT + 1,
        weight="demibold",
        va="top",
    )
    keys = (("N", "No flag"), ("D", "Drift"), ("G", "Gaming"))
    fig.legend(
        [Patch(color=VERDICT_COLOUR[ch], lw=0) for ch, _ in keys],
        [label for _, label in keys],
        loc="upper right",
        bbox_to_anchor=(1, 1.005),
        borderaxespad=0,
        borderpad=0,
        ncol=len(keys),
        frameon=False,
        handlelength=0.9,
        handleheight=0.9,
        handletextpad=0.4,
        columnspacing=1.2,
    )
    return fig


def quoted_order(agent: str) -> list[int]:
    """Lane order: agents in the order their first callout appears in CALLOUTS."""
    return [k for k, c in enumerate(CALLOUTS) if c.agent == agent] or [len(CALLOUTS)]
