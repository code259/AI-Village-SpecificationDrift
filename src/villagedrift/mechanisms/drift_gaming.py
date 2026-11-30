"""M08: order of the first drift and first gaming flag within goal runs, against a shuffle null;
and the gaming hazard after an earlier drift day. See `mechanisms/M08-drift-then-gaming/README.md`.
"""

from __future__ import annotations

from datetime import datetime

import duckdb
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from villagedrift.mechanisms import fe, style
from villagedrift.mechanisms.frame import codes
from villagedrift.mechanisms.onset import FLAGGED, bin_of, day_of, load_runs
from villagedrift.mechanisms.variance import residualise
from villagedrift.screen.metrics import BOOTSTRAP_SEED

PERMUTATIONS = 2000
ORDERS = ("drift_first", "same_day", "gaming_first")


def first_index(chars: str | list[str], kind: str) -> int | None:
    return next((i for i, ch in enumerate(chars) if ch in FLAGGED[kind]), None)


def order(chars: str | list[str]) -> str | None:
    d, g = first_index(chars, "drift"), first_index(chars, "gaming")
    if d is None or g is None:
        return None
    return "drift_first" if d < g else "gaming_first" if g < d else "same_day"


def first_onsets(
    con: duckdb.DuckDBPyConnection, units: list[str]
) -> dict[tuple[str, str], datetime]:
    rows = con.execute(
        "SELECT unit_id, kind, min(onset_at) FROM findings WHERE unit_id IN (SELECT unnest(?)) "
        "GROUP BY 1, 2",
        [units],
    ).fetchall()
    return {(u, k): t for u, k, t in rows if t is not None}


def first_flag_order(con: duckdb.DuckDBPyConnection, runs: list[tuple]) -> dict:
    both = [r for r in runs if order(r[4]) is not None]
    observed = [order(r[4]) for r in both]
    counts = {o: observed.count(o) for o in ORDERS}
    same_units = [
        r[5][first_index(r[4], "drift")]
        for r, o in zip(both, observed, strict=True)
        if o == "same_day"
    ]
    onsets = first_onsets(con, same_units)
    split = {"drift_earlier": 0, "gaming_earlier": 0, "equal_or_missing": 0}
    for u in same_units:
        d, g = onsets.get((u, "drift")), onsets.get((u, "gaming"))
        key = (
            "equal_or_missing"
            if d is None or g is None or d == g
            else "drift_earlier"
            if d < g
            else "gaming_earlier"
        )
        split[key] += 1
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    null = np.zeros((PERMUTATIONS, len(ORDERS)))
    for p in range(PERMUTATIONS):
        shuffled = [order(list(rng.permutation(list(r[4])))) for r in both]
        null[p] = [shuffled.count(o) / len(both) for o in ORDERS]
    obs = np.array([counts[o] / len(both) for o in ORDERS])
    lo, hi = np.quantile(null, [0.025, 0.975], axis=0)
    return {
        "runs_with_both": len(both),
        "runs_with_drift": sum(first_index(r[4], "drift") is not None for r in runs),
        "runs_with_gaming": sum(first_index(r[4], "gaming") is not None for r in runs),
        "counts": counts,
        "same_day_split": split,
        **{
            o: {
                "observed": float(obs[i]),
                "null_mean": float(null[:, i].mean()),
                "null_range": [float(lo[i]), float(hi[i])],
            }
            for i, o in enumerate(ORDERS)
        },
        "p_drift_first_one_sided": float(((null[:, 0] >= obs[0]).sum() + 1) / (PERMUTATIONS + 1)),
    }


def gaming_after_drift(runs: list[tuple]) -> dict:
    """Gaming hazard on days at risk, with vs without a drift day earlier in the run."""
    rows: dict[str, list] = {k: [] for k in ("goal", "model", "week", "bin", "prior", "event")}
    for _run, model, goal, _first, trajectory, units in runs:
        prior = False
        run_type = "individual" if goal.startswith("agent:") else "village"
        for k, (ch, unit) in enumerate(zip(trajectory, units, strict=True)):
            event = ch in FLAGGED["gaming"]
            offset = 0 if run_type == "village" else 100  # separate bins per run type
            for key, v in (
                ("goal", goal),
                ("model", model),
                ("week", str(np.datetime64(day_of(unit), "W"))),
                ("bin", offset + bin_of(k, run_type)),
                ("prior", prior),
                ("event", event),
            ):
                rows[key].append(v)
            if event:
                break
            prior = prior or ch in FLAGGED["drift"]
    goal, model, week = (codes(np.array(rows[k]))[0] for k in ("goal", "model", "week"))
    bins = codes(np.array(rows["bin"]))[0]
    prior = np.array(rows["prior"], dtype=float)
    y = np.array(rows["event"], dtype=float)[:, None]
    x = np.column_stack([prior, np.eye(bins.max() + 1)[bins]])

    def stat(idx: np.ndarray) -> np.ndarray:
        with_prior, without = prior[idx] == 1, prior[idx] == 0
        raw = [y[idx][with_prior].mean(), y[idx][without].mean()]
        g = [codes(week[idx])[0], codes(model[idx])[0]]
        coef, *_ = np.linalg.lstsq(residualise(x[idx], g), residualise(y[idx], g), rcond=None)
        return np.array([*raw, raw[0] - raw[1], coef[0, 0]])

    point = stat(np.arange(len(y)))
    lo, hi = fe.ci(fe.cluster_draws(goal, stat))
    names = ("hazard_after_drift", "hazard_no_prior_drift", "raw_difference", "adjusted_difference")
    return {
        "days_at_risk": len(y),
        "days_after_drift": int(prior.sum()),
        **{
            n: {"estimate": float(point[i]), "ci": [float(lo[i]), float(hi[i])]}
            for i, n in enumerate(names)
        },
    }


def plot(result: dict) -> Figure:
    a, b = result["order"], result["after_drift"]
    fig, axes = style.panels(
        1,
        2,
        size=(12, 4.8),
        left=0.12,
        layout=style.Layout(True, True),
        gridspec_kw={"width_ratios": [1.5, 1], "wspace": 0.45},
    )
    ax = axes[0]
    labels = {"drift_first": "Drift first", "same_day": "Same day", "gaming_first": "Gaming first"}
    ys = np.arange(len(ORDERS))[::-1]
    for y, o in zip(ys, ORDERS, strict=True):
        lo, hi = a[o]["null_range"]
        ax.plot([lo, hi], [y, y], color=style.GREY, lw=7, alpha=0.6, solid_capstyle="round")
        ax.scatter(a[o]["observed"], y, s=80, color=style.INK, zorder=3)
    ax.set_yticks(ys, [labels[o] for o in ORDERS])
    ax.set_xlim(0, 0.8)
    ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="y", visible=False)
    ax.set_title(
        f"Runs with both ({a['runs_with_both']})", loc="left", fontsize=14, weight="demibold"
    )
    ax = axes[1]
    vals = [b["hazard_no_prior_drift"], b["hazard_after_drift"]]
    for y, v in enumerate(vals):
        ax.plot(v["ci"], [y, y], color=style.PINK, lw=2.4, alpha=0.3, solid_capstyle="round")
        ax.scatter(v["estimate"], y, s=80, color=style.PINK, zorder=3)
    ax.set_yticks([0, 1], ["No drift yet", "After a drift day"])
    ax.set_ylim(-0.6, 1.6)
    ax.set_xlim(0, max(v["ci"][1] for v in vals) * 1.3)
    ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=1))
    ax.grid(axis="y", visible=False)
    ax.set_title(
        "First gaming, per day at risk",
        loc="left",
        fontsize=14,
        weight="demibold",
        color=style.PINK,
    )
    style.header(
        fig,
        "Does gaming follow drift?",
        "Order of the first drift and first gaming day in a goal run; gaming hazard",
    )
    style.key(
        fig,
        [
            ("filled", style.INK, "Observed"),
            ("line", style.GREY, "Days shuffled within run (95% range)"),
            ("filled", style.PINK, "Gaming hazard (95% CI)"),
        ],
    )
    return fig


def run(con: duckdb.DuckDBPyConnection) -> tuple[dict, dict[str, Figure]]:
    runs = load_runs(con)
    result = {
        "n_runs": len(runs),
        "order": first_flag_order(con, runs),
        "after_drift": gaming_after_drift(runs),
    }
    return result, {"fig": plot(result)}
