"""M08: persistence of drift (next day also drift) by whether the finding's evidence includes
the agent's memory, its chat or its handoffs; and persistence around the 2026 memory changes. See
`mechanisms/M08-memory-and-claims/README.md`.
"""

from __future__ import annotations

from datetime import date, timedelta

import duckdb
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, PercentFormatter

from villagedrift.mechanisms import fe, style
from villagedrift.mechanisms.frame import codes
from villagedrift.mechanisms.models import pp
from villagedrift.mechanisms.onset import bin_of
from villagedrift.mechanisms.runs import flagged, load_runs

ROLES = frozenset({"onset", "working_spec", "claim"})
EXPOSURES = {
    "memory": ("memory_diffs", "agent_memories"),
    "chat": ("chat_messages",),
    "handoff": ("sessions_enriched",),
}
CHANGES = {
    "2026-09-17 atomic memory saves": date(2026, 9, 17),
    "2026-10-05 memory rework": date(2026, 10, 5),
}
WINDOW = timedelta(days=21)


def drift_rows(con: duckdb.DuckDBPyConnection) -> list[dict]:
    position = {}
    for r in load_runs(con):
        for i, unit in enumerate(r["units"]):
            nxt = r["trajectory"][i + 1] if i + 1 < len(r["trajectory"]) else None
            position[unit] = (r, i, nxt)
    rows = []
    for fid, unit, agent, d, evidence in con.execute(
        "SELECT finding_id, unit_id, agent_id, day, evidence FROM findings WHERE kind = 'drift'"
    ).fetchall():
        if unit not in position or position[unit][2] is None:
            continue
        r, i, nxt = position[unit]
        tables = {e["table"] for e in evidence if e["role"] in ROLES}
        rows.append(
            {
                "finding_id": fid,
                "agent": agent,
                "goal": r["goal"],
                "day": d,
                "bin": f"{r['goal'].startswith('agent:')}-"
                f"{bin_of(i, 'individual' if r['goal'].startswith('agent:') else 'village')}",
                "persistent": flagged(nxt, "drift"),
                **{x: bool(tables & set(t)) for x, t in EXPOSURES.items()},
            }
        )
    return rows


def exposure_effects(rows: list[dict]) -> dict:
    y = np.array([float(r["persistent"]) for r in rows])[:, None]
    ex = np.column_stack([[float(r[x]) for r in rows] for x in EXPOSURES])
    bins = codes(np.array([r["bin"] for r in rows]))[0]
    x = np.column_stack([ex, np.eye(bins.max() + 1)[bins][:, 1:]])
    agents = codes(np.array([r["agent"] for r in rows]))[0]
    goals = codes(np.array([r["goal"] for r in rows]))[0]
    names = list(EXPOSURES)

    def stat(idx: np.ndarray) -> np.ndarray:
        coef, _ = fe.within(y[idx], x[idx], agents[idx])
        raw = [[y[idx][ex[idx, j] == v].mean() for v in (1, 0)] for j in range(len(names))]
        return np.concatenate([np.ravel(raw), coef[: len(names), 0]])

    point = stat(np.arange(len(rows)))
    lo, hi = fe.ci(fe.cluster_draws(goals, stat))
    out = {"n": len(rows), "persistence": float(y.mean())}
    for j, n in enumerate(names):
        k = 2 * j
        out[n] = {
            "n_exposed": int(ex[:, j].sum()),
            "persistence_exposed": {
                "estimate": float(point[k]),
                "ci": [float(lo[k]), float(hi[k])],
            },
            "persistence_unexposed": {
                "estimate": float(point[k + 1]),
                "ci": [float(lo[k + 1]), float(hi[k + 1])],
            },
            "adjusted_difference": {
                "estimate": float(point[2 * len(names) + j]),
                "ci": [float(lo[2 * len(names) + j]), float(hi[2 * len(names) + j])],
            },
        }
    return out


def memory_changes(rows: list[dict]) -> dict:
    out = {}
    for name, when in CHANGES.items():
        per: dict[str, dict[str, list[bool]]] = {}
        for r in rows:
            if when - WINDOW <= r["day"] < when + WINDOW:
                side = "after" if r["day"] >= when else "before"
                per.setdefault(r["agent"], {"before": [], "after": []})[side].append(
                    r["persistent"]
                )
        both = [
            (np.mean(v["after"]) - np.mean(v["before"]), len(v["before"]) + len(v["after"]))
            for v in per.values()
            if v["before"] and v["after"]
        ]
        if not both:
            out[name] = {"n_agents": 0}
            continue
        d, w = np.array(both).T

        def stat(idx: np.ndarray, d=d, w=w) -> np.ndarray:
            return np.array([np.average(d[idx], weights=w[idx])])

        lo, hi = fe.ci(fe.cluster_draws(np.arange(len(d)), stat))
        out[name] = {
            "n_agents": len(d),
            "difference": float(np.average(d, weights=w)),
            "ci": [float(lo[0]), float(hi[0])],
        }
    return out


def plot(result: dict) -> Figure:
    a, b = result["exposure"], result["memory_changes"]
    fig, axes = style.panels(
        1,
        2,
        size=(12, 4.8),
        left=0.15,
        layout=style.Layout(True, True),
        gridspec_kw={"width_ratios": [1.3, 1], "wspace": 0.6},
    )
    ax = axes[0]
    labels = {"memory": "Written to memory", "chat": "Announced in chat", "handoff": "In a handoff"}
    ys = np.arange(len(EXPOSURES))[::-1]
    for y, x in zip(ys, EXPOSURES, strict=True):
        for key, colour, dy in (
            ("persistence_exposed", style.TEAL, 0.12),
            ("persistence_unexposed", style.GREY, -0.12),
        ):
            e = a[x][key]
            ax.plot(e["ci"], [y + dy] * 2, color=colour, lw=2.4, alpha=0.4, solid_capstyle="round")
            ax.scatter(e["estimate"], y + dy, s=60, color=colour, zorder=3)
    ax.set_yticks(ys, [labels[x] for x in EXPOSURES])
    ax.set_xlim(0.4, 1)
    ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="y", visible=False)
    ax.set_title("Drift still there the next day", loc="left", fontsize=13, weight="demibold")
    ax = axes[1]
    names = list(CHANGES)
    for y, n in zip(range(len(names))[::-1], names, strict=True):
        if b[n].get("n_agents"):
            ax.plot(b[n]["ci"], [y, y], color=style.INK, lw=2.4, alpha=0.3, solid_capstyle="round")
            ax.scatter(b[n]["difference"], y, s=60, color=style.INK, zorder=3)
    ax.axvline(0, color=style.MUTED, lw=1)
    ax.set_yticks(range(len(names))[::-1], [n.split(" ", 1)[1].capitalize() for n in names])
    ax.set_ylim(-0.6, len(names) - 0.4)
    ax.set_xlim(-0.5, 0.5)
    ax.xaxis.set_major_formatter(FuncFormatter(pp))
    ax.grid(axis="y", visible=False)
    ax.set_title("After minus before (pp)", loc="left", fontsize=13, weight="demibold")
    style.header(
        fig,
        "Does recorded drift stick?",
        "Share of drift days followed by another drift day in the same goal run (95% CI)",
    )
    style.key(
        fig,
        [
            ("filled", style.TEAL, "Evidence includes it"),
            ("filled", style.GREY, "Does not"),
            ("filled", style.INK, "Same agents, 21 days each side"),
        ],
    )
    return fig


def run(con: duckdb.DuckDBPyConnection) -> tuple[dict, dict[str, Figure]]:
    rows = drift_rows(con)
    result = {"exposure": exposure_effects(rows), "memory_changes": memory_changes(rows)}
    return result, {"fig": plot(result)}
