"""M03: drift and gaming per model, raw and compared with peers on the same goal and day.

For each agent-day in a cell with other agents (same goal key and day, or same day), the peer
rate is the mean flag of the other agents in the cell. A model's difference is its mean of
(own flag - peer rate) over those days. The fixed-effects rates frozen in the setup are also
reported (see Deviations in `mechanisms/M03-models/README.md`).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, PercentFormatter

from villagedrift.mechanisms import fe, style
from villagedrift.mechanisms.frame import FLAG_KINDS, Frame, ModelInfo, codes, lineages

MIN_DAYS = 20  # fewer days: reported, not plotted
MIN_SHARED = 20  # fewer shared goal-days: plotted with the same-day comparison
DESIGNS = ("goal_day", "day")


def cell_keys(fr: Frame) -> dict[str, np.ndarray]:
    return {
        "goal_day": np.char.add(np.char.add(fr.goal_key, "|"), fr.day.astype(str)),
        "day": fr.day.astype(str),
    }


def goal_week_blocks(fr: Frame) -> np.ndarray:
    """Bootstrap clusters: goal key x ISO week. Goal clusters alone leave a model whose
    comparisons rest on one shared goal with a single cluster (a degenerate CI)."""
    weeks = fr.day.astype("datetime64[W]").astype(str)
    return codes(np.char.add(np.char.add(fr.goal_key, "|"), weeks))[0]


def peer_rates(y: np.ndarray, cells: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per row: mean of the other rows in its cell (columns as y), and a mask of rows that have
    at least one other row."""
    sums = np.zeros((cells.max() + 1, y.shape[1]))
    np.add.at(sums, cells, y)
    n = np.bincount(cells)[cells]
    has = n > 1
    peers = np.full(y.shape, np.nan)
    peers[has] = (sums[cells][has] - y[has]) / (n[has] - 1)[:, None]
    return peers, has


@dataclass(frozen=True)
class Groups:
    codes: np.ndarray
    names: list[str]

    def means(self, v: np.ndarray, idx: np.ndarray) -> np.ndarray:
        """Per-group nan-mean of v[idx] (rows with NaN skipped), shape (groups, columns)."""
        ok = ~np.isnan(v[idx, 0])
        g, vals = self.codes[idx][ok], v[idx][ok]
        sums = np.zeros((len(self.names), v.shape[1]))
        np.add.at(sums, g, vals)
        n = np.bincount(g, minlength=len(self.names))[:, None]
        with np.errstate(invalid="ignore"):
            return sums / n


def fe_rates(
    y: np.ndarray, model_codes: np.ndarray, n_models: int, cells: np.ndarray, days: np.ndarray
) -> np.ndarray:
    """The frozen setup's fixed-effects rate per model (overall + centred effect; NaN where not
    estimable), linear probability model absorbing `cells`."""
    multi = fe.multi_row(cells)
    linked = fe.connected(model_codes[multi], cells[multi])
    keep = np.isin(model_codes, linked)
    coef, varies = fe.within(y[keep], np.eye(n_models)[model_codes[keep]], cells[keep])
    w = np.where(varies, days, 0.0)
    return y.mean(axis=0) + coef - np.nansum(coef * w[:, None], axis=0) / w.sum()


def analyse(fr: Frame, info: dict[str, ModelInfo]) -> dict:
    model_codes, models = codes(fr.model)
    labs = sorted({info[m].lab for m in models})
    groups = {
        "model": Groups(model_codes, list(models)),
        "lab": Groups(np.array([labs.index(info[m].lab) for m in fr.model]), labs),
    }
    y = np.column_stack([fr.flags[k] for k in FLAG_KINDS])
    blocks = goal_week_blocks(fr)
    cells = {d: codes(k)[0] for d, k in cell_keys(fr).items()}
    diff, shared = {}, {}
    for d, c in cells.items():
        peers, has = peer_rates(y, c)
        diff[d], shared[d] = y - peers, has
    everything = np.arange(len(fr))

    def stat(idx: np.ndarray) -> np.ndarray:
        return np.stack(
            [np.concatenate([groups[g].means(diff[d], idx) for g in groups]) for d in DESIGNS]
        )

    point = stat(everything)
    lo, hi = fe.ci(fe.cluster_draws(blocks, stat))
    days = np.bincount(model_codes, minlength=len(models)).astype(float)
    frozen = {d: fe_rates(y, model_codes, len(models), cells[d], days) for d in DESIGNS}

    def block(i: int, kj: int) -> dict:
        return {
            d: None
            if np.isnan(point[di, i, kj])
            else {"difference": point[di, i, kj], "ci": [lo[di, i, kj], hi[di, i, kj]]}
            for di, d in enumerate(DESIGNS)
        }

    model_rows = {}
    for i, m in enumerate(models):
        rows = model_codes == i
        model_rows[m] = {
            "label": info[m].label,
            "lab": info[m].lab,
            "lineage": info[m].lineage,
            "n_days": int(rows.sum()),
            "first_day": str(fr.day[rows].min()),
            "shared_goal_days": int((rows & shared["goal_day"]).sum()),
            **{
                k: {
                    "raw": float(y[rows, kj].mean()),
                    "raw_on_shared_goal_days": _mean(y[rows & shared["goal_day"], kj]),
                    "peers_on_shared_goal_days": _mean(
                        (y - diff["goal_day"])[rows & shared["goal_day"], kj]
                    ),
                    **block(i, kj),
                    "fe_rate": {d: _num(frozen[d][i, kj]) for d in DESIGNS},
                }
                for kj, k in enumerate(FLAG_KINDS)
            },
        }
    n = len(models)
    lab_rows = {
        lab: {k: block(n + j, kj) for kj, k in enumerate(FLAG_KINDS)} for j, lab in enumerate(labs)
    }
    return {
        "n_days": len(fr),
        "overall": dict(zip(FLAG_KINDS, y.mean(axis=0).tolist(), strict=True)),
        "models": model_rows,
        "labs": lab_rows,
        "fewer_than_min_shared": sorted(
            m for m, r in model_rows.items() if r["shared_goal_days"] < MIN_SHARED
        ),
    }


def _mean(v: np.ndarray) -> float | None:
    return float(v.mean()) if len(v) else None


def _num(x: float) -> float | None:
    return None if np.isnan(x) else float(x)


# ---- figure -------------------------------------------------------------------------


def best(row: dict, kind: str) -> tuple[dict, bool]:
    """The same-goal-and-day comparison if the model has enough shared days (True), else the
    same-day one (False)."""
    k = row[kind]
    matched = row["shared_goal_days"] >= MIN_SHARED
    return (k["goal_day"], True) if matched else (k["day"], False)


def pp(x: float, _pos: int | None = None) -> str:
    return "0" if round(x * 100) == 0 else f"{x * 100:+.0f}"


def plot(result: dict) -> Figure:
    rows = [r for r in result["models"].values() if r["n_days"] >= MIN_DAYS]
    rows.sort(key=lambda r: best(r, "drift")[0]["difference"])
    fig, axes = style.panels(
        1,
        3,
        size=(12, 0.3 * len(rows) + 2.7),
        sharey=True,
        left=0.15,
        layout=style.Layout(True, True),
        gridspec_kw={"width_ratios": [0.7, 1, 1], "wspace": 0.16},
    )
    ys = np.arange(len(rows))
    raw_ax, *diff_axes = axes
    for kind in FLAG_KINDS:
        raw_ax.scatter(
            [r[kind]["raw"] for r in rows], ys, s=26, lw=0, zorder=3, color=style.KIND_COLOUR[kind]
        )
    raw_ax.set_xlim(-0.03, 1.03)
    raw_ax.set_xticks([0, 0.5, 1])
    raw_ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    raw_ax.set_title("As labelled", loc="left", fontsize=14, weight="demibold")
    for ax, kind in zip(diff_axes, FLAG_KINDS, strict=True):
        colour = style.KIND_COLOUR[kind]
        ax.axvline(0, color=style.INK, lw=1, zorder=1)
        for y, r in zip(ys, rows, strict=True):
            est, matched = best(r, kind)
            ax.plot(est["ci"], [y, y], color=colour, lw=2.4, alpha=0.3, solid_capstyle="round")
            ax.scatter(
                est["difference"],
                y,
                s=52,
                zorder=4,
                lw=1.6,
                edgecolor=colour,
                facecolor=colour if matched else "white",
            )
        ax.set_xlim(-0.8, 0.8)
        ax.set_xticks([-0.5, -0.25, 0, 0.25, 0.5])
        ax.xaxis.set_major_formatter(FuncFormatter(pp))
        ax.set_title(
            f"{kind.capitalize()} vs peers (pp)",
            loc="left",
            color=colour,
            fontsize=14,
            weight="demibold",
        )
    for ax in axes:
        ax.grid(axis="y", visible=False)
    raw_ax.set_yticks(ys, [r["label"] for r in rows], fontsize=11)
    raw_ax.set_ylim(-0.8, len(rows) - 0.2)
    style.header(
        fig,
        "Drift and gaming by model",
        "Share of agent-days, and difference from other agents on the same goal and day",
    )
    style.key(
        fig,
        [
            ("filled", style.MUTED, "Same goal and day (95% CI)"),
            ("hollow", style.MUTED, "Same day only: no shared goal"),
        ],
    )
    return fig


def run(fr: Frame) -> tuple[dict, dict[str, Figure]]:
    result = analyse(fr.standard_harness(), lineages())
    return result, {"fig": plot(result)}
