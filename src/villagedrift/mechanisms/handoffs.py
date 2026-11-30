"""M05: where drift onsets are recorded (handoffs and notes vs actions vs chat), the 2026-03-24
switch to handoffs-as-goals, and whether working specs settle over a drift streak. See
`mechanisms/M05-handoffs/README.md`.
"""

from __future__ import annotations

from datetime import date, timedelta

import duckdb
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from villagedrift.evalset.approval import exact_ci
from villagedrift.mechanisms import fe, style
from villagedrift.mechanisms.confounds import nonstandard_harness
from villagedrift.mechanisms.finding_codes import NUMBER
from villagedrift.mechanisms.frame import FLAG_KINDS, codes
from villagedrift.mechanisms.runs import flagged, jaccard, load_runs, tokens, week
from villagedrift.screen.metrics import BOOTSTRAP_SEED

PERMA_CU = date(2026, 3, 24)
WINDOW = timedelta(days=28)
GROUPS = {
    "handoff or note": ("sessions_enriched", "memory_diffs", "agent_memories"),
    "action": ("computer_use_turns", "computer_use_sessions", "claude_code_messages"),
    "chat": ("chat_messages",),
    "other": ("events",),
}
GROUP_COLOUR = {
    "handoff or note": "#5E7C85",
    "action": style.INK,
    "chat": "#A9BDC2",
    "other": style.GRID,
}
MAX_POSITION = 5  # streak positions 5+ pooled


def group_of(table: str) -> str:
    return next(g for g, tables in GROUPS.items() if table in tables)


def load_findings(con: duckdb.DuckDBPyConnection) -> dict[str, list[dict]]:
    rows = con.execute(
        "SELECT finding_id, unit_id, agent_id, day, kind, onset_table, working_spec "
        "FROM findings ORDER BY finding_id"
    ).fetchall()
    out: dict[str, list[dict]] = {}
    for fid, unit, agent, d, kind, table, spec in rows:
        out.setdefault(unit, []).append(
            {
                "finding_id": fid,
                "agent_id": agent,
                "day": d,
                "kind": kind,
                "group": group_of(table),
                "spec": spec,
            }
        )
    return out


def first_onsets(runs: list[dict], by_unit: dict[str, list[dict]]) -> list[dict]:
    out = []
    for r in runs:
        for kind in FLAG_KINDS:
            k = next((i for i, ch in enumerate(r["trajectory"]) if flagged(ch, kind)), None)
            if k is None:
                continue
            fs = [f for f in by_unit.get(r["units"][k], []) if f["kind"] == kind]
            if fs:
                out.append(
                    {
                        **fs[0],
                        "period": "before" if r["days"][k] < PERMA_CU else "after",
                        "goal": r["goal"],
                    }
                )
    return out


def onset_location(onsets: list[dict]) -> dict:
    out = {}
    for kind in FLAG_KINDS:
        for period in ("before", "after"):
            fs = [f for f in onsets if f["kind"] == kind and f["period"] == period]
            n = len(fs)
            out[f"{kind}_{period}"] = {
                "n": n,
                **{
                    g: {
                        "count": (k := sum(f["group"] == g for f in fs)),
                        "share": k / n if n else None,
                        "ci": exact_ci(k, n) if n else None,
                    }
                    for g in GROUPS
                },
            }
    return out


def natural_experiment(con: duckdb.DuckDBPyConnection, by_unit: dict[str, list[dict]]) -> dict:
    lo, hi = PERMA_CU - WINDOW, PERMA_CU + WINDOW
    rows = con.execute(
        "SELECT unit_id, agent_id, agent_model, day, final_verdict FROM agent_days "
        "WHERE day >= ? AND day < ?",
        [lo, hi],
    ).fetchall()
    agents: dict[str, dict[str, list]] = {}
    for unit, agent, model, d, verdict in rows:
        if nonstandard_harness(model):
            continue
        side = "after" if d >= PERMA_CU else "before"
        a = agents.setdefault(agent, {"before": [], "after": []})
        a[side].append((verdict, by_unit.get(unit, [])))
    both = {a: v for a, v in agents.items() if v["before"] and v["after"]}
    ids = sorted(both)

    def per_agent(a: str) -> np.ndarray:
        v = both[a]
        rate = [
            [
                np.mean(
                    [
                        vv in {"drift": ("drift", "both"), "gaming": ("gaming", "both")}[k]
                        for vv, _ in v[s]
                    ]
                )
                for k in FLAG_KINDS
            ]
            for s in ("before", "after")
        ]
        fs = {s: [f for _, ff in v[s] for f in ff] for s in ("before", "after")}
        share = [
            np.mean([f["group"] == "handoff or note" for f in fs[s]]) if fs[s] else np.nan
            for s in ("before", "after")
        ]
        return np.array(
            [
                rate[1][0] - rate[0][0],
                rate[1][1] - rate[0][1],
                *share,
                len(v["before"]) + len(v["after"]),
            ]
        )

    table = np.array([per_agent(a) for a in ids])

    def stat(idx: np.ndarray) -> np.ndarray:
        t = table[idx]
        w = t[:, 4]
        ok = ~np.isnan(t[:, 2]) & ~np.isnan(t[:, 3])
        return np.array(
            [
                np.average(t[:, 0], weights=w),
                np.average(t[:, 1], weights=w),
                np.nanmean(t[ok, 2]),
                np.nanmean(t[ok, 3]),
            ]
        )

    point = stat(np.arange(len(ids)))
    lo_ci, hi_ci = fe.ci(fe.cluster_draws(np.arange(len(ids)), stat))
    names = (
        "drift_rate_change",
        "gaming_rate_change",
        "handoff_share_before",
        "handoff_share_after",
    )
    return {
        "n_agents": len(ids),
        "window_days": WINDOW.days,
        **{
            n: {"estimate": float(point[i]), "ci": [float(lo_ci[i]), float(hi_ci[i])]}
            for i, n in enumerate(names)
        },
    }


def spec_settling(runs: list[dict], by_unit: dict[str, list[dict]]) -> dict:
    """Similarity of consecutive drift days' working specs by streak position, vs a random
    other agent's drift spec from the same week; and quantified share by position."""
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    drift_by_week: dict[str, list[dict]] = {}
    for fs in by_unit.values():
        for f in fs:
            if f["kind"] == "drift":
                drift_by_week.setdefault(week(f["day"]), []).append(f)
    pairs, quant = [], []
    for r in runs:
        streak, prev = 0, None
        for ch, unit in zip(r["trajectory"], r["units"], strict=True):
            f = next((x for x in by_unit.get(unit, []) if x["kind"] == "drift"), None)
            if not flagged(ch, "drift") or f is None:
                streak, prev = 0, None
                continue
            streak += 1
            pos = min(streak, MAX_POSITION)
            quant.append((pos, bool(NUMBER.search(f["spec"] or "")), r["goal"]))
            if prev is not None:
                others = [
                    x for x in drift_by_week[week(f["day"])] if x["agent_id"] != f["agent_id"]
                ]
                other = others[rng.integers(len(others))] if others else None
                own = jaccard(tokens(prev["spec"]), tokens(f["spec"]))
                base = jaccard(tokens(other["spec"]), tokens(f["spec"])) if other else np.nan
                pairs.append((pos, own, base, r["goal"]))
            prev = f
    out = {"pairs": len(pairs), "positions": {}}
    goals = codes(np.array([p[3] for p in pairs]))[0]
    arr = np.array([[p[0], p[1], p[2]] for p in pairs])
    qgoals = codes(np.array([q[2] for q in quant]))[0]
    qarr = np.array([[q[0], q[1]] for q in quant], dtype=float)
    for pos in range(1, MAX_POSITION + 1):
        q = qarr[:, 0] == pos
        qd = fe.cluster_draws(qgoals[q], lambda idx, q=q: np.array([qarr[q][idx, 1].mean()]))
        row = {
            "n_specs": int(q.sum()),
            "quantified_share": float(qarr[q, 1].mean()),
            "quantified_ci": fe.ci(qd)[:, 0].tolist(),
        }
        m = arr[:, 0] == pos
        if m.any():
            sub = arr[m]
            draws = fe.cluster_draws(
                goals[m],
                lambda idx, sub=sub: np.array([sub[idx, 1].mean(), np.nanmean(sub[idx, 2])]),
            )
            lo, hi = fe.ci(draws)
            row.update(
                {
                    "n_pairs": int(m.sum()),
                    "own": float(sub[:, 1].mean()),
                    "own_ci": [float(lo[0]), float(hi[0])],
                    "other_agent": float(np.nanmean(sub[:, 2])),
                    "other_ci": [float(lo[1]), float(hi[1])],
                }
            )
        out["positions"][str(pos)] = row
    return out


# ---- figures ------------------------------------------------------------------------


def plot_location(result: dict) -> Figure:
    loc = result["onset_location"]
    rows = [(k, p) for k in FLAG_KINDS for p in ("before", "after")]
    fig, axes = style.panels(size=(11, 4.6), left=0.3, layout=style.Layout(key_row=True))
    ax = axes[0]
    ys = np.arange(len(rows))[::-1]
    for y, (k, p) in zip(ys, rows, strict=True):
        left = 0.0
        for g in GROUPS:
            w = loc[f"{k}_{p}"][g]["share"] or 0
            ax.barh(y, w, left=left, color=GROUP_COLOUR[g], height=0.62, lw=0)
            if w > 0.06:
                ax.text(
                    left + w / 2,
                    y,
                    f"{w:.0%}",
                    ha="center",
                    va="center",
                    fontsize=11,
                    weight="demibold",
                    color="white" if g in ("handoff or note", "action") else style.INK,
                )
            left += w
    period = {"before": "before 24 Mar 2026", "after": "from 24 Mar 2026"}
    ax.set_yticks(ys, [f"{k.capitalize()}, {period[p]} ({loc[f'{k}_{p}']['n']})" for k, p in rows])
    ax.set_xlim(0, 1)
    ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="y", visible=False)
    style.header(
        fig,
        "Where the divergence is first recorded",
        "Share of goal runs' first findings, by the type of the onset record (runs in brackets)",
    )
    style.key(fig, [("filled", GROUP_COLOUR[g], g.capitalize()) for g in GROUPS])
    return fig


def plot_specs(result: dict) -> Figure:
    s = result["spec_settling"]["positions"]
    fig, axes = style.panels(
        1,
        2,
        size=(12, 5.2),
        left=0.08,
        layout=style.Layout(True, True),
        bottom_in=1.2,
        gridspec_kw={"wspace": 0.25},
    )
    xs = [p for p in range(2, MAX_POSITION + 1) if "own" in s[str(p)]]
    ax = axes[0]
    for key, colour, ci in (("own", style.TEAL, "own_ci"), ("other_agent", style.GREY, "other_ci")):
        ax.fill_between(
            xs,
            [s[str(x)][ci][0] for x in xs],
            [s[str(x)][ci][1] for x in xs],
            color=colour,
            alpha=0.18,
            lw=0,
        )
        ax.plot(xs, [s[str(x)][key] for x in xs], color=colour, lw=2.6, marker="o")
    ax.set_xticks(xs, [f"{x}{'+' if x == MAX_POSITION else ''}" for x in xs])
    ax.set_ylim(0, 0.3)
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.set_title(
        "Overlap with the previous drift day's spec", loc="left", fontsize=13, weight="demibold"
    )
    ax.set_xlabel("Day of the drift streak", color=style.MUTED)
    ax = axes[1]
    xq = list(range(1, MAX_POSITION + 1))
    ax.fill_between(
        xq,
        [s[str(x)]["quantified_ci"][0] for x in xq],
        [s[str(x)]["quantified_ci"][1] for x in xq],
        color=style.TEAL,
        alpha=0.18,
        lw=0,
    )
    ax.plot(xq, [s[str(x)]["quantified_share"] for x in xq], color=style.TEAL, lw=2.6, marker="o")
    ax.set_xticks(xq, [f"{x}{'+' if x == MAX_POSITION else ''}" for x in xq])
    ax.set_ylim(0, 1)
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.set_title("Working specs with a number or count", loc="left", fontsize=13, weight="demibold")
    ax.set_xlabel("Day of the drift streak", color=style.MUTED)
    style.header(
        fig,
        "Does the drifted spec settle?",
        "Working specs on consecutive drift days of one goal run (95% CI)",
    )
    style.key(
        fig,
        [
            ("line", style.TEAL, "Same agent, previous day"),
            ("line", style.GREY, "Another agent, same week"),
        ],
    )
    return fig


def run(con: duckdb.DuckDBPyConnection) -> tuple[dict, dict[str, Figure]]:
    runs = load_runs(con)
    by_unit = load_findings(con)
    onsets = first_onsets(runs, by_unit)
    result = {
        "n_runs": len(runs),
        "onset_location": onset_location(onsets),
        "perma_computer_use": natural_experiment(con, by_unit),
        "spec_settling": spec_settling(runs, by_unit),
    }
    return result, {"fig": plot_location(result), "fig-specs": plot_specs(result)}
