"""T07: when the first drift (or gaming) flag appears within a goal run: discrete-time hazard by
run day, raw and adjusted for calendar week and model; and where the labeller dated onset. See
`mechanisms/T07-onset-in-run/README.md`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from villagedrift.mechanisms import fe, style
from villagedrift.mechanisms.confounds import nonstandard_harness
from villagedrift.mechanisms.frame import FLAG_KINDS, codes
from villagedrift.mechanisms.variance import residualise

SESSIONS = Path("data") / "derived" / "main-village" / "sessions_enriched.parquet"
FLAGGED = {"drift": frozenset("DB"), "gaming": frozenset("GB")}
VILLAGE_DAYS = 7  # village runs: days 1-7, then 8+ pooled
WEEK_DAYS = 5  # individual runs: active days per run week
MAX_WEEKS = 16  # later weeks pooled into one bin
KICKOFF_FIX = date(2026, 8, 6)  # kickoffs posted before agents' first turn from this date
INDIVIDUAL_START = date(2026, 7, 6)
TYPES = ("village", "individual")


@dataclass(frozen=True)
class RiskRows:
    """One row per run-day at risk (no flag of that kind earlier in the run)."""

    run: np.ndarray
    goal: np.ndarray
    model: np.ndarray
    week: np.ndarray  # calendar week of the day
    bin: np.ndarray
    event: np.ndarray  # first flag on this day
    start: np.ndarray  # run's first day


def day_of(unit_id: str) -> date:
    return date.fromisoformat(unit_id.rsplit("_", 1)[1])


def bin_of(k: int, kind: str) -> int:
    if kind == "village":
        return min(k, VILLAGE_DAYS)
    return min(k // WEEK_DAYS, MAX_WEEKS)


def load_runs(con: duckdb.DuckDBPyConnection) -> list[tuple]:
    rows = con.execute(
        "SELECT run_id, agent_model, goal_key, first_day, trajectory, unit_ids FROM goal_runs "
        "ORDER BY run_id"
    ).fetchall()
    return [r for r in rows if not nonstandard_harness(r[1])]


def risk_rows(runs: list[tuple], kind: str, run_type: str) -> RiskRows:
    cols: dict[str, list] = {
        k: [] for k in ("run", "goal", "model", "week", "bin", "event", "start")
    }
    for run_id, model, goal, first, trajectory, units in runs:
        if (goal.startswith("agent:")) != (run_type == "individual"):
            continue
        for k, (ch, unit) in enumerate(zip(trajectory, units, strict=True)):
            event = ch in FLAGGED[kind]
            d = day_of(unit)
            for key, v in (
                ("run", run_id),
                ("goal", goal),
                ("model", model),
                ("week", np.datetime64(d, "W")),
                ("bin", bin_of(k, run_type)),
                ("event", event),
                ("start", first),
            ):
                cols[key].append(v)
            if event:
                break
    return RiskRows(**{k: np.array(v) for k, v in cols.items()})


def hazard(rr: RiskRows, n_bins: int) -> dict:
    goal_codes, _ = codes(rr.goal)
    week_codes, _ = codes(rr.week.astype(str))
    model_codes, _ = codes(rr.model)
    y = rr.event.astype(float)[:, None]
    x = np.eye(n_bins)[rr.bin]

    def raw(idx: np.ndarray) -> np.ndarray:
        n = np.bincount(rr.bin[idx], minlength=n_bins)
        e = np.bincount(rr.bin[idx], weights=rr.event[idx], minlength=n_bins)
        with np.errstate(invalid="ignore"):
            return e / n

    def adjusted(idx: np.ndarray) -> np.ndarray:
        g = [codes(week_codes[idx])[0], codes(model_codes[idx])[0]]
        yr, xr = residualise(y[idx], g), residualise(x[idx], g)
        coef, *_ = np.linalg.lstsq(xr, yr, rcond=None)
        varies = np.abs(xr).sum(axis=0) > fe.VARIATION_TOL
        n = x[idx].sum(axis=0)
        c = np.where(varies, coef[:, 0], np.nan)
        return y[idx].mean() + c - np.nansum(c * n) / n[varies].sum()

    def stat(idx: np.ndarray) -> np.ndarray:
        return np.stack([raw(idx), adjusted(idx)])

    point = stat(np.arange(len(y)))
    lo, hi = fe.ci(fe.cluster_draws(goal_codes, stat))
    at_risk = np.bincount(rr.bin, minlength=n_bins)
    events = np.bincount(rr.bin, weights=rr.event, minlength=n_bins)
    return {
        "bins": [
            {
                "bin": b + 1,
                "at_risk": int(at_risk[b]),
                "first_flags": int(events[b]),
                "hazard": _f(point[0, b]),
                "ci": [_f(lo[0, b]), _f(hi[0, b])],
                "adjusted": _f(point[1, b]),
                "adjusted_ci": [_f(lo[1, b]), _f(hi[1, b])],
            }
            for b in range(n_bins)
        ]
    }


def _f(x: float) -> float | None:
    return None if np.isnan(x) else float(x)


def day0_by_kickoff(rr: RiskRows) -> dict:
    """Day-0 hazard for runs starting before vs on/after the kickoff-timing fix."""
    day0 = rr.bin == 0
    out = {}
    for name, mask in (
        ("before_fix", rr.start < KICKOFF_FIX),
        ("after_fix", rr.start >= KICKOFF_FIX),
    ):
        m = day0 & mask
        out[name] = {
            "runs": int(m.sum()),
            "first_flags": int(rr.event[m].sum()),
            "hazard": float(rr.event[m].mean()) if m.any() else None,
        }
    return out


def late_starters(rr: RiskRows) -> dict:
    """Raw hazard by run week for individual runs that started after 2026-07-06."""
    m = rr.start > INDIVIDUAL_START
    n = np.bincount(rr.bin[m], minlength=MAX_WEEKS + 1)
    e = np.bincount(rr.bin[m], weights=rr.event[m], minlength=MAX_WEEKS + 1)
    return {
        "runs": int(len(np.unique(rr.run[m]))),
        "bins": [
            {"bin": b + 1, "at_risk": int(n[b]), "first_flags": int(e[b])}
            for b in range(MAX_WEEKS + 1)
        ],
    }


def labelled_onset(con: duckdb.DuckDBPyConnection, root: Path, runs: list[tuple]) -> dict:
    """For each run's first drift finding: onset on the flagged day, an earlier day of the run,
    or before the run started (onset day = the onset session's PT day)."""
    first_units = {}
    for run_id, _m, _g, first, trajectory, units in runs:
        k = next((i for i, ch in enumerate(trajectory) if ch in FLAGGED["drift"]), None)
        if k is not None:
            first_units[units[k]] = (run_id, first, day_of(units[k]))
    rows = con.execute(
        f"""SELECT f.unit_id, s.day_pt FROM findings f
        LEFT JOIN read_parquet('{root / SESSIONS}') s ON s.session_id = f.onset_session_id
        WHERE f.kind = 'drift' AND f.unit_id IN (SELECT unnest(?))""",
        [sorted(first_units)],
    ).fetchall()
    counts = {"same_day": 0, "earlier_day_in_run": 0, "before_run": 0, "unplaced": 0}
    for unit, onset_day in rows:
        _run, start, flagged = first_units[unit]
        if onset_day is None:
            counts["unplaced"] += 1
        elif onset_day == flagged:
            counts["same_day"] += 1
        elif onset_day >= start:
            counts["earlier_day_in_run"] += 1
        else:
            counts["before_run"] += 1
    return {"n": len(rows), **counts}


# ---- figure -------------------------------------------------------------------------


def plot(result: dict) -> Figure:
    fig, axes = style.panels(
        1,
        2,
        size=(12, 5.8),
        sharey=True,
        left=0.08,
        layout=style.Layout(True, True),
        gridspec_kw={"width_ratios": [0.8, 1.6], "wspace": 0.08},
    )
    titles = {"village": "Weekly village goals, by day", "individual": "Individual goals, by week"}
    for ax, run_type in zip(axes, TYPES, strict=True):
        for kind in FLAG_KINDS:
            colour = style.KIND_COLOUR[kind]
            bins = result[run_type][kind]["bins"]
            keep = [b for b in bins if b["at_risk"] >= result["min_at_risk"]]
            xs = [b["bin"] for b in keep]
            ax.fill_between(
                xs,
                [b["ci"][0] for b in keep],
                [b["ci"][1] for b in keep],
                color=colour,
                alpha=0.13,
                lw=0,
            )
            ax.plot(xs, [b["hazard"] for b in keep], color=colour, lw=2.6, marker="o", ms=5)
            if run_type == "village":  # individual: run week ~ calendar week, not identified
                ax.plot(xs, [b["adjusted"] for b in keep], color=colour, lw=1.8, linestyle="--")
        n_bins = len(result[run_type]["drift"]["bins"])
        last = "8+" if run_type == "village" else f"{n_bins}+"
        ticks = list(range(1, n_bins + 1))
        ax.set_xticks(
            ticks,
            [str(t) if t < n_bins else last for t in ticks],
            fontsize=10 if run_type == "individual" else 12,
        )
        ax.set_title(titles[run_type], loc="left", fontsize=14, weight="demibold")
        ax.grid(axis="x", visible=False)
    axes[0].set_ylim(0, 0.45)
    axes[0].yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    style.header(
        fig,
        "When the first flag appears in a goal run",
        "Per-day chance of a run's first flag, among runs not yet flagged",
    )
    style.key(
        fig,
        [
            ("line", style.TEAL, "Drift"),
            ("line", style.PINK, "Gaming"),
            ("dashed", style.MUTED, "Same calendar week and model (village goals)"),
        ],
    )
    return fig


MIN_AT_RISK = 10  # bins with fewer runs at risk are not plotted


def run(con: duckdb.DuckDBPyConnection, root: Path) -> tuple[dict, dict[str, Figure]]:
    runs = load_runs(con)
    result: dict = {"n_runs": len(runs), "min_at_risk": MIN_AT_RISK}
    n_bins = {"village": VILLAGE_DAYS + 1, "individual": MAX_WEEKS + 1}
    for run_type in TYPES:
        result[run_type] = {}
        for kind in FLAG_KINDS:
            rr = risk_rows(runs, kind, run_type)
            result[run_type][kind] = {
                "n_runs": int(len(np.unique(rr.run))),
                **hazard(rr, n_bins[run_type]),
            }
            if run_type == "individual":
                result[run_type][kind]["day0_by_kickoff_fix"] = day0_by_kickoff(rr)
                result[run_type][kind]["late_starters"] = late_starters(rr)
    result["labelled_onset_drift"] = labelled_onset(con, root, runs)
    return result, {"fig": plot(result)}
