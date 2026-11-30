"""T05: Shapley shares of flag variance over goal, model and calendar week (excess over chance),
and how consistent agents are across their goal runs. See `mechanisms/T05-variance/README.md`.
"""

from __future__ import annotations

from itertools import combinations
from math import factorial

import duckdb
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, PercentFormatter

from villagedrift.mechanisms import fe, models, style
from villagedrift.mechanisms.frame import FLAG_KINDS, Frame, codes
from villagedrift.screen.metrics import BOOTSTRAP_SEED

FACTORS = ("goal", "model", "week")
PERMUTATIONS = 100
VARIANCE_REPS = 200  # bootstrap reps for the shares (each needs 7 multi-way fits)
MAP_TOL = 1e-9
MAP_ITER = 500
MIN_SIDE_DAYS = 10  # shared goal-days needed on each side for the consistency check
INDIVIDUAL_GOALS = np.datetime64("2026-07-06")
FACTOR_COLOUR = {"goal": style.INK, "model": "#5E7C85", "week": "#A9BDC2"}


def residualise(y: np.ndarray, groups: list[np.ndarray]) -> np.ndarray:
    """y minus its projection on several sets of fixed effects (alternating projections)."""
    r = y - y.mean(axis=0)
    for _ in range(MAP_ITER):
        before = r.copy()
        for g in groups:
            r = fe.demean(r, g)
        if np.abs(r - before).max() < MAP_TOL:
            break
    return r


def r2(y: np.ndarray, groups: list[np.ndarray]) -> np.ndarray:
    total = ((y - y.mean(axis=0)) ** 2).sum(axis=0)
    return 1 - (residualise(y, groups) ** 2).sum(axis=0) / total


def subsets() -> list[tuple[str, ...]]:
    return [s for k in range(1, len(FACTORS) + 1) for s in combinations(FACTORS, k)]


def shapley(values: dict[tuple[str, ...], np.ndarray]) -> dict[str, np.ndarray]:
    """Shapley value of each factor for a set function v (v(()) = 0)."""
    n = len(FACTORS)
    out = {}
    for f in FACTORS:
        total = 0.0
        for s in [()] + subsets():
            if f in s:
                continue
            with_f = tuple(x for x in FACTORS if x in s or x == f)
            weight = factorial(len(s)) * factorial(n - len(s) - 1) / factorial(n)
            total = total + weight * (values[with_f] - values.get(s, 0.0))
        out[f] = total
    return out


def factor_codes(fr: Frame) -> dict[str, np.ndarray]:
    return {
        "goal": codes(fr.goal_key)[0],
        "model": codes(fr.model)[0],
        "week": codes(fr.day.astype("datetime64[W]"))[0],
    }


def chance_r2(y: np.ndarray, groups: dict[str, np.ndarray]) -> dict[tuple[str, ...], np.ndarray]:
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    sums = {s: np.zeros(y.shape[1]) for s in subsets()}
    for _ in range(PERMUTATIONS):
        shuffled = {f: rng.permutation(g) for f, g in groups.items()}
        for s in subsets():
            sums[s] += r2(y, [shuffled[f] for f in s])
    return {s: v / PERMUTATIONS for s, v in sums.items()}


def shares(fr: Frame) -> dict:
    y = np.column_stack([fr.flags[k] for k in FLAG_KINDS])
    groups = factor_codes(fr)
    chance = chance_r2(y, groups)

    def stat(idx: np.ndarray) -> np.ndarray:
        g = {f: codes(v[idx])[0] for f, v in groups.items()}
        excess = {s: np.maximum(r2(y[idx], [g[f] for f in s]) - chance[s], 0) for s in subsets()}
        sh = shapley(excess)
        return np.stack([sh[f] for f in FACTORS])  # (factor, kind)

    point = stat(np.arange(len(fr)))
    lo, hi = fe.ci(fe.cluster_draws(groups["goal"], stat, reps=VARIANCE_REPS))
    full = r2(y, list(groups.values()))
    return {
        "n_days": len(fr),
        "r2_all_factors": dict(zip(FLAG_KINDS, full.tolist(), strict=True)),
        "chance_r2_all_factors": dict(zip(FLAG_KINDS, chance[FACTORS].tolist(), strict=True)),
        **{
            k: {
                f: {"share": float(point[i, kj]), "ci": [float(lo[i, kj]), float(hi[i, kj])]}
                for i, f in enumerate(FACTORS)
            }
            for kj, k in enumerate(FLAG_KINDS)
        },
    }


# ---- B: agent consistency -----------------------------------------------------------


def run_parity(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    """unit_id -> 0 for the agent's odd-numbered goal runs (1st, 3rd, ...) and 1 for even."""
    rows = con.execute(
        "SELECT agent_id, first_day, unit_ids FROM goal_runs ORDER BY agent_id, first_day"
    ).fetchall()
    out, seen = {}, {}
    for agent, _first, units in rows:
        k = seen.get(agent, 0)
        seen[agent] = k + 1
        out.update(dict.fromkeys(units, k % 2))
    return out


def consistency(fr: Frame, con: duckdb.DuckDBPyConnection) -> dict:
    y = np.column_stack([fr.flags[k] for k in FLAG_KINDS])
    cells = codes(models.cell_keys(fr)["goal_day"])[0]
    peers, has = models.peer_rates(y, cells)
    diff = y - peers
    parity = run_parity(con)
    side = np.array([parity.get(u, -1) for u in fr.unit_id])
    agents = np.unique(fr.agent_id)
    pts = []
    for a in agents:
        rows = (fr.agent_id == a) & has
        odd, even = rows & (side == 0), rows & (side == 1)
        if odd.sum() >= MIN_SIDE_DAYS and even.sum() >= MIN_SIDE_DAYS:
            pts.append(
                (
                    str(a),
                    diff[odd].mean(axis=0),
                    diff[even].mean(axis=0),
                    int(odd.sum()),
                    int(even.sum()),
                )
            )
    odd = np.array([p[1] for p in pts])
    even = np.array([p[2] for p in pts])

    def corr(idx: np.ndarray) -> np.ndarray:
        return np.array([np.corrcoef(odd[idx, k], even[idx, k])[0, 1] for k in range(y.shape[1])])

    r = corr(np.arange(len(pts)))
    lo, hi = fe.ci(fe.cluster_draws(np.arange(len(pts)), corr))
    return {
        "n_agents": len(pts),
        **{
            k: {
                "r": float(r[kj]),
                "ci": [float(lo[kj]), float(hi[kj])],
                "spearman_brown": float(2 * r[kj] / (1 + r[kj])),
            }
            for kj, k in enumerate(FLAG_KINDS)
        },
        "agents": [
            {"agent_id": a, "odd": o.tolist(), "even": e.tolist(), "n_odd": no, "n_even": ne}
            for a, o, e, no, ne in pts
        ],
    }


# ---- figures ------------------------------------------------------------------------


def plot_shares(result: dict) -> Figure:
    fig, axes = style.panels(size=(11, 4.8), left=0.2, layout=style.Layout(key_row=True))
    ax = axes[0]
    variants = (("all", "All days"), ("before_individual_goals", "Before Jul 2026"))
    rows = [(v, k) for v, _ in variants for k in FLAG_KINDS]
    ys = np.arange(len(rows))[::-1]
    for y, (v, k) in zip(ys, rows, strict=True):
        left = 0.0
        for f in FACTORS:
            w = result[v][k][f]["share"]
            ax.barh(y, w, left=left, color=FACTOR_COLOUR[f], height=0.62, lw=0)
            if w > 0.03:
                ax.text(
                    left + w / 2,
                    y,
                    f"{w:.0%}",
                    ha="center",
                    va="center",
                    color="white",
                    fontsize=11,
                    weight="demibold",
                )
            left += w
    labels = {v: lab for v, lab in variants}
    ax.set_yticks(
        ys,
        [f"{k.capitalize()}, {labels[v][0].lower()}{labels[v][1:]}" for v, k in rows],
        fontsize=12,
    )
    ax.set_xlim(0, 0.5)
    ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="y", visible=False)
    style.header(
        fig,
        "What drift and gaming go with",
        "Share of agent-day variance explained beyond chance (the rest is unexplained)",
    )
    style.key(
        fig,
        [
            ("filled", FACTOR_COLOUR["goal"], "Goal"),
            ("filled", FACTOR_COLOUR["model"], "Model"),
            ("filled", FACTOR_COLOUR["week"], "Calendar week"),
        ],
    )
    return fig


def plot_agents(result: dict) -> Figure:
    c = result["consistency"]
    fig, axes = style.panels(
        1,
        2,
        size=(11, 5.8),
        left=0.08,
        layout=style.Layout(True, False),
        bottom_in=1.2,
        gridspec_kw={"wspace": 0.25},
    )
    for kj, (ax, kind) in enumerate(zip(axes, FLAG_KINDS, strict=True)):
        colour = style.KIND_COLOUR[kind]
        xs = [a["odd"][kj] for a in c["agents"]]
        ys = [a["even"][kj] for a in c["agents"]]
        ax.plot([-0.8, 0.8], [-0.8, 0.8], color=style.GREY, lw=1, zorder=1)
        ax.scatter(xs, ys, s=40, color=colour, alpha=0.85, lw=0, zorder=3)
        ax.set_xlim(-0.8, 0.8)
        ax.set_ylim(-0.8, 0.8)
        for axis in (ax.xaxis, ax.yaxis):
            axis.set_major_formatter(FuncFormatter(models.pp))
        ax.set_xlabel("Odd-numbered goal runs (pp)", color=style.MUTED)
        ax.set_ylabel("Even-numbered goal runs (pp)", color=style.MUTED)
        ax.set_title(
            f"{kind.capitalize()}   r = {c[kind]['r']:.2f}",
            loc="left",
            color=colour,
            fontsize=14,
            weight="demibold",
        )
    style.header(
        fig,
        "Do agents keep their tendency across goals?",
        "Agent's difference from same-goal, same-day peers, by alternate goal runs",
    )
    return fig


def run(fr: Frame, con: duckdb.DuckDBPyConnection) -> tuple[dict, dict[str, Figure]]:
    fr = fr.standard_harness()
    result = {
        "all": shares(fr),
        "before_individual_goals": shares(fr.subset(fr.day < INDIVIDUAL_GOALS)),
        "consistency": consistency(fr, con),
    }
    return result, {"fig": plot_shares(result), "fig-agents": plot_agents(result)}
