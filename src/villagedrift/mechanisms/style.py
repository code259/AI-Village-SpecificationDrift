"""One plot style for every `mechanisms/` figure: serif title, sans text, light grid, few colours.

Colours carry meaning across figures: drift is teal, gaming is pink, "either" is ink, and
context (other models, raw values) is grey.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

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
    plt.rcParams.update({
        "font.family": sans, "font.size": 12, "text.color": INK,
        "axes.edgecolor": GREY, "axes.labelcolor": INK, "axes.grid": True,
        "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
        "grid.color": GRID, "grid.linewidth": 1.0, "axes.axisbelow": True,
        "xtick.color": MUTED, "ytick.color": INK, "xtick.labelsize": 12, "ytick.labelsize": 13,
        "xtick.major.size": 0, "ytick.major.size": 0, "xtick.major.pad": 8,
        "svg.fonttype": "none", "savefig.facecolor": "white", "figure.facecolor": "white",
    })  # fmt: skip


CAPTION_GAP = 0.035  # figure fraction between the axes top and the caption baseline


def figure(size: tuple[float, float] = FIGSIZE, left: float = 0.12) -> tuple[Figure, plt.Axes]:
    """A figure with room above the axes for the title and the axis caption."""
    apply()
    fig, ax = plt.subplots(figsize=size)
    fig.subplots_adjust(left=left, right=0.95, top=0.74, bottom=0.15)
    return fig, ax


def header(fig: Figure, ax: plt.Axes, title: str, caption: str) -> None:
    """Serif title at the top left; bold caption (what the axis measures) above the axes."""
    left = 0.04
    fig.text(left, 0.94, title, fontsize=22, family=_first_font(SERIF), va="top")
    fig.text(left, ax.get_position().y1 + CAPTION_GAP, caption, fontsize=13,
             weight="demibold", va="bottom")  # fmt: skip
    fig.text(left, 0.03, CREDIT, fontsize=10, color=MUTED)


def save(fig: Figure, out_dir: Path, name: str = "fig") -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = [out_dir / f"{name}.png", out_dir / f"{name}.svg"]
    for p in paths:
        fig.savefig(p, dpi=DPI, metadata={"Date": None} if p.suffix == ".svg" else None)
    plt.close(fig)
    return paths
