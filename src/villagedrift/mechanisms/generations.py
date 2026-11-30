"""T04: drift, gaming and recovery from drift against model release date.

Per-model points are the T03 peer differences; slopes are fitted on agent-days with day (or goal x
day) fixed effects. Recovery comes from day-to-day transitions inside goal runs. See
`mechanisms/T04-generations/README.md`.
"""

from __future__ import annotations

from datetime import date

import duckdb
import matplotlib.dates as mdates
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, PercentFormatter

from villagedrift.mechanisms import fe, models, style
from villagedrift.mechanisms.confounds import nonstandard_harness
from villagedrift.mechanisms.frame import FLAG_KINDS, Frame, codes, lineages, snapshot_date
from villagedrift.screen.metrics import BOOTSTRAP_REPS, BOOTSTRAP_SEED

EPOCH = np.datetime64("2025-01-01")
YEAR_DAYS = 365.25
SCAFFOLD_SETTING_MODELS = ("deepseek-reasoner", "claude-3-opus-20240229")  # sensitivity
DESIGNS = {"day": "day", "goal_day": "goal_day"}
MIN_TRANSITIONS = 5  # fewer drift days with a next day: recovery not plotted
FLAGGED = frozenset("DB")  # trajectory characters with drift


def release_dates(fr: Frame) -> dict[str, date]:
    """Snapshot date in the model string, else the model's first day in the frame."""
    out = {}
    for m in np.unique(fr.model):
        first = fr.day[fr.model == m].min().astype(date)
        out[str(m)] = snapshot_date(str(m)) or first
    return out


def to_years(d: date | np.ndarray) -> np.ndarray:
    return (np.datetime64(d, "D") - EPOCH).astype(float) / YEAR_DAYS


# ---- slopes on agent-days -----------------------------------------------------------


def slopes(fr: Frame, released: dict[str, date]) -> dict:
    y = np.column_stack([fr.flags[k] for k in FLAG_KINDS])
    x = np.array([to_years(released[m]) for m in fr.model])[:, None]
    cells = {d: codes(k)[0] for d, k in models.cell_keys(fr).items()}
    goal_codes, _ = codes(fr.goal_key)

    def stat(idx: np.ndarray) -> np.ndarray:
        return np.stack([fe.within(y[idx], x[idx], cells[d][idx])[0][0] for d in DESIGNS])

    point = stat(np.arange(len(fr)))
    draws = fe.cluster_draws(goal_codes, stat)
    lo, hi = fe.ci(draws)
    dlo, dhi = fe.ci(draws[:, :, 0] - draws[:, :, 1])
    return {
        d: {
            **{
                k: {"per_year": float(point[i, kj]), "ci": [float(lo[i, kj]), float(hi[i, kj])]}
                for kj, k in enumerate(FLAG_KINDS)
            },
            "drift_minus_gaming": {
                "per_year": float(point[i, 0] - point[i, 1]),
                "ci": [float(dlo[i]), float(dhi[i])],
            },
        }
        for i, d in enumerate(DESIGNS)
    }


# ---- recovery from drift ------------------------------------------------------------


def recovery_counts(con: duckdb.DuckDBPyConnection) -> dict[str, dict]:
    """Per model: drift days with a next day in the run (n), how many had no drift the next day
    (left), and the same for the next two days (n2, left2)."""
    rows = con.execute("SELECT agent_model, trajectory FROM goal_runs").fetchall()
    out: dict[str, dict] = {}
    for model, trajectory in rows:
        if nonstandard_harness(model):
            continue
        c = out.setdefault(model, {"n": 0, "left": 0, "n2": 0, "left2": 0})
        flags = [ch in FLAGGED for ch in trajectory]
        for i, flagged in enumerate(flags):
            if not flagged:
                continue
            if i + 1 < len(flags):
                c["n"] += 1
                c["left"] += not flags[i + 1]
            if i + 2 < len(flags):
                c["n2"] += 1
                c["left2"] += not (flags[i + 1] or flags[i + 2])
    return out


def wls_slope(x: np.ndarray, y: np.ndarray, w: np.ndarray) -> float:
    xm, ym = np.average(x, weights=w), np.average(y, weights=w)
    return float(np.sum(w * (x - xm) * (y - ym)) / np.sum(w * (x - xm) ** 2))


def recovery(counts: dict[str, dict], released: dict[str, date]) -> dict:
    out = {}
    for key, n_key in (("next_day", "n"), ("next_two_days", "n2")):
        left_key = "left" if n_key == "n" else "left2"
        ms = [m for m, c in counts.items() if c[n_key] >= MIN_TRANSITIONS]
        x = np.array([to_years(released[m]) for m in ms])
        w = np.array([counts[m][n_key] for m in ms], dtype=float)
        y = np.array([counts[m][left_key] for m in ms]) / w
        rng = np.random.default_rng(BOOTSTRAP_SEED)
        draws = []
        for _ in range(BOOTSTRAP_REPS):
            pick = rng.integers(0, len(ms), len(ms))
            if np.ptp(x[pick]) > 0:
                draws.append(wls_slope(x[pick], y[pick], w[pick]))
        lo, hi = fe.ci(np.array(draws))
        out[key] = {
            "per_year": wls_slope(x, y, w),
            "ci": [float(lo), float(hi)],
            "pooled": float(y @ w / w.sum()),
            "models": {
                m: {"rate": float(r), "n": int(n)} for m, r, n in zip(ms, y, w, strict=True)
            },
        }
    return out


# ---- figures ------------------------------------------------------------------------


def _slope_line(
    ax,
    slope: float,
    ci: list[float],
    x: np.ndarray,
    y: np.ndarray,
    w: np.ndarray,
    colour: str,
    dashed: bool = False,
) -> None:
    """The fitted slope through the weighted centroid of the points, with its CI as a fan."""
    xm, ym = np.average(x, weights=w), np.average(y, weights=w)
    xs = np.linspace(x.min(), x.max(), 50)
    dates = EPOCH + (xs * YEAR_DAYS).astype("timedelta64[D]")
    if not dashed:
        ax.fill_between(
            dates,
            ym + ci[0] * (xs - xm),
            ym + ci[1] * (xs - xm),
            color=colour,
            alpha=0.12,
            lw=0,
            zorder=0,
        )
    ax.plot(
        dates,
        ym + slope * (xs - xm),
        color=colour,
        lw=2.2,
        zorder=2,
        linestyle="--" if dashed else "-",
    )


def _date_axis(ax, months: tuple[int, ...] = (1, 7)) -> None:
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=months))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))


def plot_rates(result: dict) -> Figure:
    rows = {m: r for m, r in result["models"].items() if r["n_days"] >= models.MIN_DAYS}
    fig, axes = style.panels(
        1,
        2,
        size=(12, 6.4),
        sharey=True,
        left=0.08,
        layout=style.Layout(True, True),
        gridspec_kw={"wspace": 0.08},
    )
    for ax, kind in zip(axes, FLAG_KINDS, strict=True):
        colour = style.KIND_COLOUR[kind]
        xs, ys, ws = [], [], []
        for r in rows.values():
            est, matched = models.best(r, kind)
            when = date.fromisoformat(r["release_date"])
            ax.scatter(
                when,
                est["difference"],
                s=12 + r["n_days"] / 3,
                zorder=3,
                lw=1.5,
                edgecolor=colour,
                facecolor=colour if matched else "white",
                alpha=0.9,
            )
            xs.append(to_years(when))
            ys.append(est["difference"])
            ws.append(r["n_days"])
        x, y, w = np.array(xs), np.array(ys), np.array(ws, dtype=float)
        for d, dashed in (("day", False), ("goal_day", True)):
            s = result["slopes"][d][kind]
            _slope_line(ax, s["per_year"], s["ci"], x, y, w, colour, dashed)
        ax.axhline(0, color=style.INK, lw=1, zorder=1)
        ax.set_ylim(-0.85, 0.85)
        ax.yaxis.set_major_formatter(FuncFormatter(models.pp))
        _date_axis(ax)
        ax.set_title(kind.capitalize(), loc="left", color=colour, fontsize=15, weight="demibold")
    style.header(
        fig,
        "Drift and gaming by model release date",
        "Difference from other agents on the same day (percentage points)",
    )
    style.key(
        fig,
        [
            ("filled", style.MUTED, "Model, same goal and day"),
            ("hollow", style.MUTED, "Model, same day only"),
            ("line", style.MUTED, "Trend, same day (95% CI)"),
            ("dashed", style.MUTED, "Trend, same goal and day"),
        ],
    )
    return fig


LINEAGE_COLS = 4


def plot_lineages(result: dict) -> Figure:
    """One small panel per lineage with at least two plotted models: drift and gaming peer
    differences in release order."""
    info = lineages()
    rows = {m: r for m, r in result["models"].items() if r["n_days"] >= models.MIN_DAYS}
    by_lineage: dict[str, list[str]] = {}
    for m in rows:
        by_lineage.setdefault(info[m].lineage, []).append(m)
    names = sorted(
        (n for n, ms in by_lineage.items() if len(ms) > 1), key=lambda n: (-len(by_lineage[n]), n)
    )
    n_rows = -(-len(names) // LINEAGE_COLS)
    fig, axes = style.panels(
        n_rows,
        LINEAGE_COLS,
        size=(12, 2.5 * n_rows + 2),
        sharex=True,
        sharey=True,
        left=0.07,
        layout=style.Layout(True, True),
        gridspec_kw={"hspace": 0.55, "wspace": 0.1},
    )
    for ax, name in zip(axes, names, strict=False):
        ms = sorted(by_lineage[name], key=lambda m: rows[m]["release_date"])
        dates = [date.fromisoformat(rows[m]["release_date"]) for m in ms]
        for kind in FLAG_KINDS:
            colour = style.KIND_COLOUR[kind]
            vals = [models.best(rows[m], kind) for m in ms]
            ax.plot(dates, [v[0]["difference"] for v in vals], color=colour, lw=2, zorder=2)
            for d, (est, matched) in zip(dates, vals, strict=True):
                ax.scatter(
                    d,
                    est["difference"],
                    s=34,
                    zorder=3,
                    lw=1.4,
                    edgecolor=colour,
                    facecolor=colour if matched else "white",
                )
        ax.axhline(0, color=style.INK, lw=0.8, zorder=1)
        ax.set_title(name, loc="left", fontsize=12, weight="demibold")
        ax.set_ylim(-0.85, 0.85)
        ax.set_yticks([-0.5, 0, 0.5])
        ax.yaxis.set_major_formatter(FuncFormatter(models.pp))
        _date_axis(ax, (1,))
        ax.tick_params(labelsize=10)
    for ax in axes[len(names) :]:
        ax.set_visible(False)
    style.header(
        fig,
        "Drift and gaming within each model lineage",
        "Difference from other agents on the same day (percentage points)",
    )
    style.key(
        fig,
        [
            ("line", style.TEAL, "Drift"),
            ("line", style.PINK, "Gaming"),
            ("hollow", style.MUTED, "Same day only: no shared goal"),
        ],
    )
    return fig


def plot_recovery(result: dict) -> Figure:
    rec = result["recovery"]["next_day"]
    fig, ax = style.figure(size=(11, 5.6), left=0.09)
    xs, ys, ws = [], [], []
    for m, r in rec["models"].items():
        when = date.fromisoformat(result["models"][m]["release_date"])
        ax.scatter(when, r["rate"], s=12 + r["n"] / 2, color=style.TEAL, zorder=3, lw=0, alpha=0.85)
        xs.append(to_years(when))
        ys.append(r["rate"])
        ws.append(r["n"])
    _slope_line(
        ax,
        rec["per_year"],
        rec["ci"],
        np.array(xs),
        np.array(ys),
        np.array(ws, dtype=float),
        style.TEAL,
    )
    ax.set_ylim(0, 1)
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    _date_axis(ax)
    style.header(
        fig,
        "Recovery from drift by model release date",
        "Share of drift days followed by a day without drift, same goal",
    )
    return fig


def run(fr: Frame, con: duckdb.DuckDBPyConnection) -> tuple[dict, dict[str, Figure]]:
    fr = fr.standard_harness()
    released = release_dates(fr)
    per_model = models.analyse(fr, lineages())
    for m, r in per_model["models"].items():
        r["release_date"] = released[m].isoformat()
        r["snapshot_date"] = bool(snapshot_date(m))
    keep = ~np.isin(fr.model, SCAFFOLD_SETTING_MODELS)
    result = {
        "n_days": len(fr),
        "models": per_model["models"],
        "slopes": slopes(fr, released),
        "slopes_without_scaffold_setting_models": slopes(fr.subset(keep), released),
        "recovery": recovery(recovery_counts(con), released),
    }
    figures = {
        "fig": plot_rates(result),
        "fig-lineages": plot_lineages(result),
        "fig-recovery": plot_recovery(result),
    }
    return result, figures
