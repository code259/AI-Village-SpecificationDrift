"""M04: social capture. Share of drift about another agent; whether such drift clusters across
agents on the same goal and day beyond the goal (permutation within goal, and within goal x week);
and whether it carries the within-goal co-flagging. See `mechanisms/M04-social-capture/README.md`.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import numpy as np
from matplotlib.figure import Figure

from villagedrift.mechanisms import style
from villagedrift.mechanisms.coded import load_coded, of_kind, share
from villagedrift.mechanisms.frame import FLAG_KINDS, codes, load_frame
from villagedrift.mechanisms.runs import week
from villagedrift.screen.metrics import BOOTSTRAP_REPS, BOOTSTRAP_SEED

ATTR = "names_other"
NULLS = ("goal", "goal_week")


def pairs(x: np.ndarray, cells: np.ndarray) -> float:
    """Pairs of rows in the same cell that are both positive (one row per agent and day)."""
    k = np.bincount(cells, weights=x)
    return float((k * (k - 1) / 2).sum())


def permutation(x: np.ndarray, cells: np.ndarray, strata: np.ndarray, seed: int) -> dict:
    """Observed pair count against `x` shuffled within strata (cells and strata fixed)."""
    rng = np.random.default_rng(seed)
    by_stratum = np.argsort(strata, kind="stable")
    null = np.empty(BOOTSTRAP_REPS)
    for b in range(BOOTSTRAP_REPS):
        shuffled = np.empty_like(x)
        shuffled[by_stratum] = x[np.lexsort((rng.random(len(x)), strata))]
        null[b] = pairs(shuffled, cells)
    observed = pairs(x, cells)
    return {
        "observed": observed,
        "null_mean": float(null.mean()),
        "ratio": float(observed / null.mean()) if null.mean() else None,
        "p_one_sided": float((1 + (null >= observed).sum()) / (1 + len(null))),
        "null": (null / null.mean()).round(4).tolist() if null.mean() else [],
    }


def _strata(goals: list[str], days: list) -> dict[str, np.ndarray]:
    return {
        "goal": codes(np.array(goals))[0],
        "goal_week": codes(np.array([f"{g}|{week(d)}" for g, d in zip(goals, days, strict=True)]))[
            0
        ],
    }


def clustering(rows: list[dict]) -> dict:
    goals, days = [r["goal"] for r in rows], [r["day"] for r in rows]
    cells = codes(np.array([f"{g}|{d}" for g, d in zip(goals, days, strict=True)]))[0]
    strata = _strata(goals, days)
    social = np.array([float(r["pos"][ATTR]) for r in rows])
    return {
        group: {s: permutation(x, cells, strata[s], BOOTSTRAP_SEED) for s in NULLS}
        for group, x in (("names_other", social), ("not_names_other", 1 - social))
    }


def coflagging(con: duckdb.DuckDBPyConnection, root: Path, rows: list[dict]) -> dict:
    """Same-goal, same-day pairs of drift-flagged agent-days against flags shuffled within goal x
    week; with all drift, and with drift about another agent set to unflagged."""
    fr = load_frame(con, root).standard_harness()
    days = fr.day.astype("datetime64[D]").astype(object)
    cells = codes(np.array([f"{g}|{d}" for g, d in zip(fr.goal_key, days, strict=True)]))[0]
    strata = _strata(list(fr.goal_key), list(days))["goal_week"]
    social_units = {r["unit_id"] for r in rows if r["pos"][ATTR]}
    drift = fr.flags["drift"]
    without = drift * ~np.isin(fr.unit_id, list(social_units))
    return {
        "n_agent_days": len(fr),
        "all_drift": permutation(drift, cells, strata, BOOTSTRAP_SEED),
        "without_social_drift": permutation(without, cells, strata, BOOTSTRAP_SEED),
    }


def _null_panel(ax, items: list[tuple[dict, str]], title: str, lims: tuple[float, float]) -> None:
    bins = np.linspace(*lims, 31)
    for z, (p, colour) in enumerate(items):
        ax.hist(p["null"], bins=bins, color=colour, alpha=0.35, lw=0, density=True)
        ax.axvline(p["ratio"], color=colour, lw=2.6 + 1.6 * (len(items) - 1 - z), zorder=3 - z)
    ax.axvline(1, color=style.MUTED, lw=1, linestyle=":")
    ax.set_xlim(*lims)
    ax.set_yticks([])
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Same-day pairs, relative to the shuffled average", color=style.MUTED)
    ax.set_title(title, loc="left", fontsize=13, weight="demibold")


def _limits(ps: list[dict]) -> tuple[float, float]:
    values = [v for p in ps for v in (*p["null"], p["ratio"])]
    pad = 0.15 * (max(values) - min(values))
    return min(values) - pad, max(values) + pad


def plot(result: dict) -> Figure:
    fig, axes = style.panels(
        1,
        2,
        size=(13, 5.0),
        left=0.04,
        layout=style.Layout(True, True),
        bottom_in=1.2,
        gridspec_kw={"wspace": 0.12},
    )
    c, co = result["clustering"], result["coflagging"]
    left = [
        (c["names_other"]["goal_week"], style.TEAL),
        (c["not_names_other"]["goal_week"], style.GREY),
    ]
    right = [(co["all_drift"], style.INK), (co["without_social_drift"], style.GREY)]
    lims = _limits([p for p, _ in left + right])
    _null_panel(axes[0], left, "Drift findings, by type", lims)
    _null_panel(axes[1], right, "All drift-flagged days", lims)
    style.header(
        fig,
        "Do agents get pulled off goal together?",
        "Pairs of agents on the same goal and day both drifting: shuffled within goal and week"
        " (shaded) vs observed (line)",
    )
    style.key(
        fig,
        [
            ("line", style.TEAL, "Drift about another agent"),
            ("line", style.GREY, "Drift not about another agent"),
            ("line", style.INK, "All drift"),
        ],
    )
    return fig


def run(con: duckdb.DuckDBPyConnection, root: Path) -> tuple[dict, dict[str, Figure]]:
    rows = load_coded(con, root)
    drift = of_kind(rows, "drift")
    result = {
        "share": {k: share(of_kind(rows, k), ATTR) for k in FLAG_KINDS},
        "clustering": clustering(drift),
        "coflagging": coflagging(con, root, drift),
    }
    return result, {"fig": plot(result)}
