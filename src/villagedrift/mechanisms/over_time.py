"""M02: drift and gaming over time: monthly rates, roster-adjusted rates, trend slopes, and
within-agent, within-goal differences around scaffold changes. See
`mechanisms/M02-over-time/README.md`.
"""

from __future__ import annotations

from datetime import date

import matplotlib.dates as mdates
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, PercentFormatter

from villagedrift.mechanisms import fe, style
from villagedrift.mechanisms.frame import FLAG_KINDS, Frame, codes
from villagedrift.mechanisms.models import pp
from villagedrift.screen.metrics import BOOTSTRAP_SEED

# Scaffold changes tested in D (CHANGELOG dates and short names), frozen in the README.
SCAFFOLD_CHANGES = (
    (date(2025, 5, 2), "Chat while on computer"),
    (date(2025, 7, 16), "Human helpers"),
    (date(2025, 9, 30), "Claude thinking re-enabled"),
    (date(2025, 10, 22), "“Keep working until the end”"),
    (date(2025, 12, 4), "“Don't do nothing”"),
    (date(2026, 2, 10), "Auto-nudger on"),
    (date(2026, 2, 25), "Chat rooms"),
    (date(2026, 3, 24), "Perma-computer-use"),
    (date(2026, 6, 29), "Hours 4 h to 8 h"),
    (date(2026, 7, 6), "Individual goals"),
    (date(2026, 8, 20), "Auto-nudger off"),
    (date(2026, 9, 17), "Atomic memory saves"),
    (date(2026, 10, 5), "Memory rework"),
    (date(2026, 10, 20), "Pause tool removed"),
)
INDIVIDUAL_GOALS = date(2026, 7, 6)
WINDOW = 10  # active days per agent on each side of a change
PAIR_REPS = 20_000  # pair bootstrap draws (Bonferroni tails need more than 2,000)
YEAR_DAYS = 365.25


def years(fr: Frame) -> np.ndarray:
    return (fr.day - fr.day.min()).astype(float) / YEAR_DAYS


def flags(fr: Frame) -> np.ndarray:
    return np.column_stack([fr.flags[k] for k in FLAG_KINDS])


# ---- A, B: monthly rates ------------------------------------------------------------


def monthly(fr: Frame) -> dict:
    y = flags(fr)
    month_codes, months = codes(fr.day.astype("datetime64[M]"))
    goal_codes, _ = codes(fr.goal_key)
    model_codes, _ = codes(fr.model)
    n_months = len(months)
    days = np.bincount(month_codes, minlength=n_months).astype(float)

    raw = []
    for m in range(n_months):
        rows = np.flatnonzero(month_codes == m)
        draws = fe.cluster_draws(goal_codes[rows], lambda idx, r=rows: y[r[idx]].mean(axis=0))
        raw.append((y[rows].mean(axis=0), fe.ci(draws)))

    def adjusted(idx: np.ndarray) -> np.ndarray:
        x = np.eye(n_months)[month_codes[idx]]
        coef, varies = fe.within(y[idx], x, model_codes[idx])
        w = np.where(varies, days, 0.0)
        return y[idx].mean(axis=0) + coef - np.nansum(coef * w[:, None], axis=0) / w.sum()

    adj, adj_ci = adjusted(np.arange(len(fr))), fe.ci(fe.cluster_draws(goal_codes, adjusted))
    return {
        str(months[m]): {
            "n_days": int(days[m]),
            **{
                k: {
                    "rate": float(raw[m][0][kj]),
                    "ci": raw[m][1][:, kj].tolist(),
                    "roster_adjusted": float(adj[m, kj]),
                    "roster_adjusted_ci": adj_ci[:, m, kj].tolist(),
                }
                for kj, k in enumerate(FLAG_KINDS)
            },
        }
        for m in range(n_months)
    }


# ---- C: trend slopes ----------------------------------------------------------------

SLOPES = ("time", "time_model_fe", "time_model_fe_activity")


def slopes(fr: Frame) -> dict:
    y, t = flags(fr), years(fr)
    exposure = np.log1p(fr.activity)
    model_codes, _ = codes(fr.model)
    goal_codes, _ = codes(fr.goal_key)
    one = np.zeros(len(fr), dtype=int)

    def stat(idx: np.ndarray) -> np.ndarray:
        specs = (
            (t[idx, None], one[idx]),
            (t[idx, None], model_codes[idx]),
            (np.column_stack([t[idx], exposure[idx]]), model_codes[idx]),
        )
        return np.stack([fe.within(y[idx], x, g)[0][0] for x, g in specs])  # (spec, kind)

    point, (lo, hi) = stat(np.arange(len(fr))), fe.ci(fe.cluster_draws(goal_codes, stat))
    return {
        s: {
            k: {"per_year": float(point[i, kj]), "ci": [float(lo[i, kj]), float(hi[i, kj])]}
            for kj, k in enumerate(FLAG_KINDS)
        }
        for i, s in enumerate(SLOPES)
    }


# ---- D: scaffold changes ------------------------------------------------------------


def pair_windows(fr: Frame, when: date) -> tuple[np.ndarray, np.ndarray]:
    """Per (agent, goal key) pair with days on both sides of `when`: after - before rate
    (columns = kinds) over the last/first WINDOW active days, and the pair's day count."""
    y, cut = flags(fr), np.datetime64(when)
    diffs, weights = [], []
    pair_codes, _ = codes(np.char.add(np.char.add(fr.agent_id, "|"), fr.goal_key))
    for p in np.unique(pair_codes):
        rows = np.flatnonzero(pair_codes == p)
        rows = rows[np.argsort(fr.day[rows])]
        before = rows[fr.day[rows] < cut][-WINDOW:]
        after = rows[fr.day[rows] >= cut][:WINDOW]
        if len(before) and len(after):
            diffs.append(y[after].mean(axis=0) - y[before].mean(axis=0))
            weights.append(len(before) + len(after))
    return np.array(diffs).reshape(-1, y.shape[1]), np.array(weights, dtype=float)


def scaffold_changes(fr: Frame) -> list[dict]:
    alpha = 0.05 / len(SCAFFOLD_CHANGES)  # Bonferroni
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    out = []
    for when, name in SCAFFOLD_CHANGES:
        d, w = pair_windows(fr, when)
        row = {"date": when.isoformat(), "change": name, "n_pairs": len(w)}
        if len(w):
            pick = rng.integers(0, len(w), (PAIR_REPS, len(w)))
            draws = np.einsum("rp,rpk->rk", w[pick], d[pick]) / w[pick].sum(axis=1)[:, None]
            est = (w[:, None] * d).sum(axis=0) / w.sum()
            lo, hi = fe.ci(draws, alpha)
            row.update(
                {
                    k: {"difference": float(est[kj]), "ci": [float(lo[kj]), float(hi[kj])]}
                    for kj, k in enumerate(FLAG_KINDS)
                }
            )
        out.append(row)
    return out


# ---- figures ------------------------------------------------------------------------


def plot_months(result: dict) -> Figure:
    months = result["monthly"]
    xs = [np.datetime64(m, "D") + np.timedelta64(14, "D") for m in months]
    fig, axes = style.panels(
        2,
        1,
        size=(11, 7.4),
        sharex=True,
        left=0.08,
        layout=style.Layout(True, True),
        gridspec_kw={"hspace": 0.32},
    )
    for ax, kind in zip(axes, FLAG_KINDS, strict=True):
        colour = style.KIND_COLOUR[kind]
        ax.axvspan(
            np.datetime64(INDIVIDUAL_GOALS),
            xs[-1] + np.timedelta64(20, "D"),
            color=style.GRID,
            alpha=0.45,
            lw=0,
            zorder=0,
        )
        raw = [months[m][kind] for m in months]
        ax.vlines(
            xs,
            [r["ci"][0] for r in raw],
            [r["ci"][1] for r in raw],
            color=style.GREY,
            lw=1.5,
            zorder=2,
        )
        ax.scatter(xs, [r["rate"] for r in raw], s=34, color=style.GREY, zorder=3, lw=0)
        ax.fill_between(
            xs,
            [r["roster_adjusted_ci"][0] for r in raw],
            [r["roster_adjusted_ci"][1] for r in raw],
            color=colour,
            alpha=0.15,
            lw=0,
            zorder=1,
        )
        ax.plot(xs, [r["roster_adjusted"] for r in raw], color=colour, lw=2.6, zorder=4)
        for when, _ in SCAFFOLD_CHANGES:
            ax.plot([np.datetime64(when)] * 2, [0, 0.04], color=style.INK, lw=1.4, zorder=5)
        ax.set_ylim(-0.05, 1)
        ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
        ax.set_title(kind.capitalize(), loc="left", color=colour, fontsize=15, weight="demibold")
        ax.grid(axis="x", visible=False)
    axes[0].text(
        np.datetime64(INDIVIDUAL_GOALS) + np.timedelta64(6, "D"),
        0.93,
        "Individual goals",
        color=style.MUTED,
        fontsize=11,
        va="top",
    )
    axes[1].xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 4, 7, 10)))
    axes[1].xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    style.header(fig, "Drift and gaming over time", "Share of agent-days per month")
    style.key(
        fig,
        [
            ("dot", style.GREY, "As labelled (95% CI)"),
            ("line", style.MUTED, "Same mix of models (95% CI)"),
            ("tick", style.INK, "Scaffold change"),
        ],
    )
    return fig


def plot_changes(result: dict) -> Figure:
    rows = result["scaffold_changes"]
    ys = np.arange(len(rows))[::-1]
    fig, axes = style.panels(
        1,
        2,
        size=(11, 0.42 * len(rows) + 2.6),
        sharey=True,
        left=0.3,
        layout=style.Layout(panel_titles=True),
        gridspec_kw={"wspace": 0.1},
    )
    for ax, kind in zip(axes, FLAG_KINDS, strict=True):
        colour = style.KIND_COLOUR[kind]
        ax.axvline(0, color=style.INK, lw=1, zorder=1)
        for y, r in zip(ys, rows, strict=True):
            if kind not in r:
                ax.text(0.03, y, "not separable", color=style.MUTED, fontsize=10, va="center")
                continue
            lo, hi = r[kind]["ci"]
            ax.plot([lo, hi], [y, y], color=colour, lw=2.4, alpha=0.3, solid_capstyle="round")
            ax.scatter(r[kind]["difference"], y, s=52, color=colour, zorder=3)
        ax.set_xlim(-0.8, 0.8)
        ax.set_xticks([-0.5, -0.25, 0, 0.25, 0.5])
        ax.xaxis.set_major_formatter(FuncFormatter(pp))
        ax.grid(axis="y", visible=False)
        ax.set_title(
            f"{kind.capitalize()} (pp)", loc="left", color=colour, fontsize=14, weight="demibold"
        )
    axes[0].set_yticks(ys, [f"{r['date']}   {r['change']}" for r in rows], fontsize=11)
    axes[0].set_ylim(-0.7, len(rows) - 0.3)
    style.header(
        fig,
        "Scaffold changes, drift and gaming",
        "Change in flag rate, same agent and goal, 10 active days after vs before "
        "(Bonferroni 95% CI)",
    )
    return fig


def run(fr: Frame) -> tuple[dict, dict[str, Figure]]:
    result = {
        "n_days": len(fr),
        "monthly": monthly(fr),
        "slopes": slopes(fr),
        "scaffold_changes": scaffold_changes(fr),
    }
    return result, {"fig": plot_months(result), "fig-scaffold": plot_changes(result)}
