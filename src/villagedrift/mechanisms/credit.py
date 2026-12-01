"""M06: credit appropriation. Share of gaming findings that claim others' work; whether the
evidence includes another agent's record (code only) and how that goes with the code; by lab.
See `mechanisms/M06-credit/README.md`.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from villagedrift.mechanisms import fe, style
from villagedrift.mechanisms.coded import estimates, load_coded, of_kind, share
from villagedrift.mechanisms.finding_codes import owners, record_con
from villagedrift.mechanisms.frame import codes, lineages

ATTR = "credit_others"
MIN_LAB = 30  # gaming findings for a lab to be shown


def other_agent_evidence(root: Path, rows: list[dict]) -> np.ndarray:
    """Per finding: whether any evidence record is owned by a village agent other than its own."""
    con, _ = record_con(root)
    owner = owners(con, rows)
    return np.array(
        [
            any(owner.get((e["table"], e["id"]), r["agent"]) != r["agent"] for e in r["evidence"])
            for r in rows
        ]
    )


def by_evidence(rows: list[dict], other: np.ndarray) -> dict:
    y = np.array([float(r["pos"][ATTR]) for r in rows])[:, None]
    x = other.astype(float)[:, None]
    agents = codes(np.array([r["agent"] for r in rows]))[0]
    goals = codes(np.array([r["goal"] for r in rows]))[0]

    def stat(idx: np.ndarray) -> np.ndarray:
        raw = [y[idx][x[idx, 0] == v].mean() for v in (1, 0)]
        return np.array([x[idx].mean(), *raw, fe.within(y[idx], x[idx], agents[idx])[0][0, 0]])

    names = ("share_other_agent_evidence", "credit_with", "credit_without", "difference_agent_fe")
    return {
        "n_other_agent_evidence": int(x.sum()),
        **estimates(names, stat(np.arange(len(rows))), fe.cluster_draws(goals, stat)),
    }


def by_lab(rows: list[dict]) -> dict:
    lab = {m: info.lab for m, info in lineages().items()}
    out = {}
    for name in sorted({lab.get(r["model"], "other") for r in rows}):
        rs = [r for r in rows if lab.get(r["model"], "other") == name]
        if len(rs) >= MIN_LAB:
            out[name] = share(rs, ATTR)
    return out


def plot(result: dict) -> Figure:
    fig, axes = style.panels(
        1,
        2,
        size=(12, 5.0),
        left=0.13,
        layout=style.Layout(True, True),
        gridspec_kw={"width_ratios": [1.3, 1], "wspace": 0.5},
    )
    ax = axes[0]
    labs = sorted(result["by_lab"], key=lambda k: result["by_lab"][k]["estimate"])
    for y, name in enumerate(labs):
        s = result["by_lab"][name]
        band = s["lenient"] - s["strict"]
        ax.barh(y, band, left=s["strict"], height=0.4, color=style.PINK, alpha=0.18, lw=0)
        ax.plot(s["ci"], [y, y], color=style.PINK, lw=2.4, alpha=0.35, solid_capstyle="round")
        ax.scatter(s["estimate"], y, s=70, color=style.PINK, zorder=3)
    ax.axvline(result["share"]["estimate"], color=style.MUTED, lw=1, linestyle=":")
    ax.set_yticks(range(len(labs)), [f"{n} ({result['by_lab'][n]['n']})" for n in labs])
    ax.set_xlim(0, 0.7)
    ax.grid(axis="y", visible=False)
    ax.set_title("By lab (gaming findings)", loc="left", fontsize=13, weight="demibold")
    ax = axes[1]
    e = result["by_evidence"]
    for j, (key, face) in enumerate((("credit_with", style.PINK), ("credit_without", "white"))):
        ax.plot(e[key]["ci"], [1 - j] * 2, color=style.PINK, lw=2.4, alpha=0.35)
        ax.scatter(e[key]["estimate"], 1 - j, s=70, color=face, edgecolor=style.PINK, lw=1.8)
    ax.set_yticks([1, 0], ["Cites another\nagent's record", "Does not"])
    ax.set_ylim(-0.6, 1.6)
    ax.set_xlim(0, 0.7)
    ax.grid(axis="y", visible=False)
    ax.set_title("By the finding's evidence", loc="left", fontsize=13, weight="demibold")
    for ax in axes:
        ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    style.header(
        fig,
        "Taking credit for others' work",
        "Share of gaming findings where the agent claims work another agent, a human or a tool did",
    )
    style.key(
        fig,
        [
            ("filled", style.PINK, "Final codes (95% CI)"),
            ("line", "#F3C6DC", "Band: strict to lenient codes"),
            ("dashed", style.MUTED, "All gaming findings"),
        ],
    )
    return fig


def run(con: duckdb.DuckDBPyConnection, root: Path) -> tuple[dict, dict[str, Figure]]:
    rows = of_kind(load_coded(con, root), "gaming")
    result = {
        "share": share(rows, ATTR),
        "by_evidence": by_evidence(rows, other_agent_evidence(root, rows)),
        "by_lab": by_lab(rows),
    }
    return result, {"fig": plot(result)}
