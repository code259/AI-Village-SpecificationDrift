"""One plot style for every `mechanisms/` figure: serif title, sans text, light grid, few colours.

Colours carry meaning across figures: drift is teal, gaming is pink, "either" is ink, and
context (other models, raw values) is grey.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

INK = "#1F2A30"
MUTED = "#66767B"
GRID = "#E4EAEA"
GREY = "#C3CDCD"
TEAL = "#1FA89A"
PINK = "#D6448E"
KIND_COLOUR = {"either": INK, "drift": TEAL, "gaming": PINK}

SERIF = ("Charter", "Georgia", "PT Serif", "DejaVu Serif")
SANS = ("Avenir Next", "Helvetica Neue", "Helvetica", "DejaVu Sans")
FIGSIZE = (10, 5.6)  # inches; 2,000 x 1,120 px at DPI
SHORT = (10, 4.6)  # for a few rows of dots
DPI = 200
CREDIT = "Data: AI Digest, AI Village"  # the dataset terms ask for this citation


def _first_font(names: Sequence[str]) -> str:
    available = {f.name for f in font_manager.fontManager.ttflist}
    return next((n for n in names if n in available), names[-1])


def apply() -> None:
    sans = _first_font(SANS)
    plt.rcParams.update(
        {
            "font.family": sans,
            "font.size": 12,
            "text.color": INK,
            "axes.edgecolor": GREY,
            "axes.labelcolor": INK,
            "axes.grid": True,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.spines.left": False,
            "grid.color": GRID,
            "grid.linewidth": 1.0,
            "axes.axisbelow": True,
            "xtick.color": MUTED,
            "ytick.color": INK,
            "xtick.labelsize": 12,
            "ytick.labelsize": 13,
            "xtick.major.size": 0,
            "ytick.major.size": 0,
            "xtick.major.pad": 8,
            "svg.fonttype": "none",
            "savefig.facecolor": "white",
            "figure.facecolor": "white",
        }
    )


TITLE_IN = 0.32  # inches from the top edge to the title's top
TOP_IN = 1.3  # inches above the axes for title, caption and key
BOTTOM_IN = 0.8  # inches below the axes for tick labels and the credit
CAPTION_IN = 0.22  # inches between the axes top and the caption baseline
PANEL_TITLE_IN = 0.42  # extra caption offset when panels have their own titles
LEFT = 0.04  # figure fraction of the title, caption and credit
KEY_ROW_IN = 0.36  # a key on its own row sits this far below the caption


@dataclass(frozen=True)
class Layout:
    """What sits between the title and the axes: the caption always; panel titles and a key
    row when asked for. Stored on the figure so header() and key() agree with panels()."""

    panel_titles: bool = False
    key_row: bool = False

    @property
    def caption_gap_in(self) -> float:
        return (
            CAPTION_IN
            + (PANEL_TITLE_IN if self.panel_titles else 0)
            + (KEY_ROW_IN if self.key_row else 0)
        )


def panels(
    nrows: int = 1,
    ncols: int = 1,
    size: tuple[float, float] = FIGSIZE,
    left: float = 0.12,
    layout: Layout = Layout(),
    bottom_in: float = BOTTOM_IN,
    **kw,
) -> tuple[Figure, list[plt.Axes]]:
    """A grid of axes with room above for the title, caption, key and panel titles."""
    apply()
    fig, axes = plt.subplots(nrows, ncols, figsize=size, squeeze=False, **kw)
    h = size[1]
    top_in = TOP_IN + layout.caption_gap_in - CAPTION_IN
    fig.subplots_adjust(left=left, right=0.95, top=1 - top_in / h, bottom=bottom_in / h)
    fig.vd_layout = layout
    return fig, list(axes.flat)


def figure(size: tuple[float, float] = FIGSIZE, left: float = 0.12) -> tuple[Figure, plt.Axes]:
    fig, axes = panels(size=size, left=left)
    return fig, axes[0]


def caption_y(fig: Figure) -> float:
    return fig.axes[0].get_position().y1 + fig.vd_layout.caption_gap_in / fig.get_figheight()


def header(fig: Figure, title: str, caption: str) -> None:
    """Serif title at the top left; bold caption (what the axis measures) above the axes."""
    h = fig.get_figheight()
    fig.text(LEFT, 1 - TITLE_IN / h, title, fontsize=22, family=_first_font(SERIF), va="top")
    fig.text(LEFT, caption_y(fig), caption, fontsize=13, weight="demibold", va="bottom")
    fig.text(LEFT, 0.22 / h, CREDIT, fontsize=10, color=MUTED)


MARKERS = {
    "filled": {"marker": "o", "markersize": 9, "markeredgewidth": 1.8},
    "hollow": {"marker": "o", "markersize": 9, "markeredgewidth": 1.8, "markerfacecolor": "white"},
    "dot": {"marker": "o", "markersize": 6, "markeredgewidth": 0},
    "line": {"marker": None, "linewidth": 2.5, "linestyle": "-"},
    "dashed": {"marker": None, "linewidth": 2, "linestyle": "--"},
    "tick": {"marker": "|", "markersize": 12, "markeredgewidth": 1.6},
}


def key(fig: Figure, items: list[tuple[str, str, str]]) -> None:
    """A one-row legend of (marker kind, colour, label): on its own row under the caption if the
    layout has one, else at the right of the caption row."""
    handles = [
        Line2D(
            [],
            [],
            color=colour,
            **{
                "linestyle": "none",
                "markeredgecolor": colour,
                "markerfacecolor": colour,
                **MARKERS[kind],
            },
        )
        for kind, colour, _ in items
    ]
    h = fig.get_figheight()
    y = caption_y(fig) - 0.06 / h
    if fig.vd_layout.key_row:
        loc, anchor = "lower left", (LEFT - 0.01, y - KEY_ROW_IN / h)
    else:
        loc, anchor = "lower right", (0.95, y)
    fig.legend(
        handles,
        [label for *_, label in items],
        loc=loc,
        ncol=len(items),
        bbox_to_anchor=anchor,
        frameon=False,
        fontsize=12,
        labelcolor=MUTED,
        handletextpad=0.5,
        columnspacing=1.6,
    )


def save(fig: Figure, out_dir: Path, name: str = "fig") -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = [out_dir / f"{name}.png", out_dir / f"{name}.svg"]
    for p in paths:
        fig.savefig(p, dpi=DPI, metadata={"Date": None} if p.suffix == ".svg" else None)
    plt.close(fig)
    return paths
