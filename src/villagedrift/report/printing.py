"""The `mechanisms` style scaled to print: figures are drawn at the size they appear on the page."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt

from villagedrift.mechanisms import style

MECHANISMS = Path("mechanisms")
FONT = 7.0  # points, at print size
DPI = 300
INK = "#111111"  # near-black for all report text


def apply() -> None:
    style.apply()
    plt.rcParams.update(
        {
            "font.size": FONT,
            "xtick.labelsize": FONT,
            "ytick.labelsize": FONT,
            "xtick.major.pad": 3,
            "ytick.major.pad": 2,
            "grid.linewidth": 0.6,
            "lines.linewidth": 1.2,
            "pdf.fonttype": 42,
            # one text colour: all labels and ticks in ink, no greys
            "text.color": INK,
            "axes.labelcolor": INK,
            "xtick.color": INK,
            "ytick.color": INK,
            "legend.labelcolor": INK,
        }
    )


def results(root: Path, folder: str) -> dict:
    return json.loads((root / MECHANISMS / folder / "results.json").read_text())


def save(fig: plt.Figure, out_dir: Path, name: str) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = [out_dir / f"{name}.pdf", out_dir / f"{name}.png"]
    for p in paths:
        fig.savefig(p, dpi=DPI, metadata={"CreationDate": None} if p.suffix == ".pdf" else None)
    plt.close(fig)
    return paths
