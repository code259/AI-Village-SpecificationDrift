"""M09: carryover across goal switches: early drift in a new run after a drifted vs clean end of
the previous run, dose by previous-run length, working-spec similarity across the switch, and
onsets dated before the run. See `mechanisms/M09-goal-switch/README.md`.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from villagedrift.mechanisms import fe, style
from villagedrift.mechanisms.frame import FLAG_KINDS, codes
from villagedrift.mechanisms.runs import flagged, jaccard, load_runs, tokens, week
from villagedrift.screen.metrics import BOOTSTRAP_SEED

SESSIONS = Path("data") / "derived" / "main-village" / "sessions_enriched.parquet"
EARLY_DAYS = 3


def switches(runs: list[dict]) -> list[dict]:
    out = []
    for prev, new in zip(runs, runs[1:], strict=False):
        if prev["agent_id"] != new["agent_id"]:
            continue
        out.append(
            {
                "agent": new["agent_id"],
                "goal": new["goal"],
                "prev": prev,
                "new": new,
                "week": week(new["first_day"]),
                "log_prev_len": float(np.log(len(prev["units"]))),
                **{f"prev_end_{k}": flagged(prev["trajectory"][-1], k) for k in FLAG_KINDS},
                **{
                    f"early_{k}": any(flagged(c, k) for c in new["trajectory"][:EARLY_DAYS])
                    for k in FLAG_KINDS
                },
            }
        )
    return out


def carryover(sw: list[dict]) -> dict:
    goals = codes(np.array([s["goal"] for s in sw]))[0]
    agents = codes(np.array([s["agent"] for s in sw]))[0]
    out = {}
    for k in FLAG_KINDS:
        y = np.array([float(s[f"early_{k}"]) for s in sw])[:, None]
        x = np.array([float(s[f"prev_end_{k}"]) for s in sw])[:, None]
        dose = np.array([s["log_prev_len"] for s in sw])[:, None]

        def stat(idx: np.ndarray, y=y, x=x, dose=dose) -> np.ndarray:
            g, a = goals[idx], agents[idx]
            raw = [y[idx][x[idx, 0] == v].mean() for v in (1, 0)]
            b_goal = fe.within(y[idx], x[idx], g)[0][0, 0]
            b_agent = fe.within(y[idx], x[idx], a)[0][0, 0]
            m = x[idx, 0] == 1
            b_dose = fe.within(y[idx][m], dose[idx][m], g[m])[0][0, 0] if m.sum() > 2 else np.nan
            return np.array([*raw, b_goal, b_agent, b_dose])

        point = stat(np.arange(len(sw)))
        lo, hi = fe.ci(fe.cluster_draws(goals, stat))
        names = (
            "early_after_flagged_end",
            "early_after_clean_end",
            "difference_goal_fe",
            "difference_agent_fe",
            "dose_per_log_day",
        )
        out[k] = {
            "n_switches": len(sw),
            "n_flagged_end": int(x.sum()),
            **{
                n: {"estimate": _f(point[i]), "ci": [_f(lo[i]), _f(hi[i])]}
                for i, n in enumerate(names)
            },
        }
    return out


def _f(x: float) -> float | None:
    return None if np.isnan(x) else float(x)


def last_spec(con: duckdb.DuckDBPyConnection, units: list[str]) -> str | None:
    row = con.execute(
        "SELECT working_spec FROM findings WHERE unit_id IN (SELECT unnest(?)) "
        "ORDER BY day DESC, finding_id DESC LIMIT 1",
        [units],
    ).fetchone()
    return row[0] if row else None


def text_carryover(con: duckdb.DuckDBPyConnection, sw: list[dict]) -> dict:
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    prev_spec = {id(s): last_spec(con, s["prev"]["units"]) for s in sw}
    by_week: dict[str, list[dict]] = {}
    for s in sw:
        if prev_spec[id(s)]:
            by_week.setdefault(s["week"], []).append(s)
    pairs = []
    for s in sw:
        own = prev_spec[id(s)]
        if not own:
            continue
        early = con.execute(
            "SELECT working_spec FROM findings WHERE kind = 'drift' "
            "AND unit_id IN (SELECT unnest(?))",
            [s["new"]["units"][:EARLY_DAYS]],
        ).fetchall()
        others = [o for o in by_week[s["week"]] if o["agent"] != s["agent"]]
        for (spec,) in early:
            other = prev_spec[id(others[rng.integers(len(others))])] if others else None
            pairs.append(
                (
                    jaccard(tokens(own), tokens(spec)),
                    jaccard(tokens(other), tokens(spec)) if other else np.nan,
                    s["goal"],
                )
            )
    arr = np.array([[p[0], p[1]] for p in pairs])
    goals = codes(np.array([p[2] for p in pairs]))[0]
    draws = fe.cluster_draws(
        goals,
        lambda idx: np.array(
            [arr[idx, 0].mean(), np.nanmean(arr[idx, 1]), np.nanmean(arr[idx, 0] - arr[idx, 1])]
        ),
    )
    lo, hi = fe.ci(draws)
    point = [arr[:, 0].mean(), np.nanmean(arr[:, 1]), np.nanmean(arr[:, 0] - arr[:, 1])]
    return {
        "n_findings": len(pairs),
        **{
            n: {"estimate": float(point[i]), "ci": [float(lo[i]), float(hi[i])]}
            for i, n in enumerate(("own_previous", "other_agent_previous", "difference"))
        },
        "own": arr[:, 0].round(4).tolist(),
        "other": arr[:, 1].round(4).tolist(),
    }


def onsets_before_run(con: duckdb.DuckDBPyConnection, root: Path, runs: list[dict]) -> dict:
    start = {u: r["first_day"] for r in runs for u in r["units"]}
    rows = con.execute(
        f"""SELECT f.unit_id, f.kind, s.day_pt FROM findings f
        JOIN read_parquet('{root / SESSIONS}') s ON s.session_id = f.onset_session_id"""
    ).fetchall()
    before = [(u, k) for u, k, d in rows if u in start and d < start[u]]
    return {
        "findings": len(before),
        **{k: sum(kk == k for _, kk in before) for k in FLAG_KINDS},
        "units": len({u for u, _ in before}),
    }


def plot(result: dict) -> Figure:
    c, t = result["carryover"], result["text"]
    fig, axes = style.panels(
        1,
        2,
        size=(12, 5.0),
        left=0.1,
        layout=style.Layout(True, True),
        gridspec_kw={"width_ratios": [1.2, 1], "wspace": 0.35},
    )
    ax = axes[0]
    for j, k in enumerate(FLAG_KINDS):
        colour = style.KIND_COLOUR[k]
        for dx, key, face in (
            (-0.12, "early_after_flagged_end", colour),
            (0.12, "early_after_clean_end", "white"),
        ):
            e = c[k][key]
            ax.plot([j + dx] * 2, e["ci"], color=colour, lw=2.4, alpha=0.35, solid_capstyle="round")
            ax.scatter(j + dx, e["estimate"], s=70, color=face, edgecolor=colour, lw=1.8, zorder=3)
    ax.set_xticks([0, 1], ["Drift", "Gaming"])
    ax.set_xlim(-0.5, 1.5)
    ax.set_ylim(0, 1)
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="x", visible=False)
    ax.set_title(
        f"Flagged in the first {EARLY_DAYS} days of the new goal",
        loc="left",
        fontsize=13,
        weight="demibold",
    )
    ax = axes[1]
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    for j, (key, colour) in enumerate((("own", style.TEAL), ("other", style.GREY))):
        vals = np.array(t[key], dtype=float)
        vals = vals[~np.isnan(vals)]
        ax.scatter(
            j + rng.uniform(-0.18, 0.18, len(vals)), vals, s=10, color=colour, alpha=0.45, lw=0
        )
        est = t["own_previous" if key == "own" else "other_agent_previous"]
        ax.plot([j - 0.28, j + 0.28], [est["estimate"]] * 2, color=style.INK, lw=2.4)
    ax.set_xticks([0, 1], ["Own previous spec", "Another agent's"])
    ax.set_xlim(-0.5, 1.5)
    ax.set_ylim(0, 0.35)
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="x", visible=False)
    ax.set_title(
        "Overlap of the new drift spec with a previous one",
        loc="left",
        fontsize=13,
        weight="demibold",
    )
    style.header(
        fig,
        "Does drift carry over to the next goal?",
        "Goal switches by the same agent: early flags in the new run, and working-spec overlap",
    )
    style.key(
        fig,
        [
            ("filled", style.MUTED, "Previous run ended flagged"),
            ("hollow", style.MUTED, "Previous run ended clean"),
            ("line", style.INK, "Mean overlap"),
        ],
    )
    return fig


def run(con: duckdb.DuckDBPyConnection, root: Path) -> tuple[dict, dict[str, Figure]]:
    runs = load_runs(con)
    sw = switches(runs)
    result = {
        "n_switches": len(sw),
        "carryover": carryover(sw),
        "text": text_carryover(con, sw),
        "onsets_before_run": onsets_before_run(con, root, runs),
    }
    return result, {"fig": plot(result)}
