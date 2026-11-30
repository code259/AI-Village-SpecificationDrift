"""T00: checks of the census labels against confounds the trends must handle: goal overrides the
labeller could not see, labeller error by lab and era, and activity. See
`mechanisms/T00-confounds/README.md`.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import date
from pathlib import Path

import duckdb
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from villagedrift.census.final_validation import era_of
from villagedrift.census.trajectories import KINDS
from villagedrift.evalset.approval import exact_ci
from villagedrift.evalset.split import load_labels
from villagedrift.evalset.store import Paths
from villagedrift.mechanisms import fe, style
from villagedrift.mechanisms.frame import FLAG_KINDS, Frame, codes, lineages

DERIVED = Path("data") / "derived" / "main-village"
READS_OUT = Path("data") / "derived" / "mechanisms" / "t00_rest_reads.json"  # raw text: not in git
E09 = Path("experiments") / "E09-final-validation"
WINDOWS = {  # CHANGELOG override windows, inclusive PT days
    "charity overrides": (date(2026, 3, 31), date(2026, 4, 27)),
    "leader room": (date(2026, 5, 26), date(2026, 6, 7)),
    "#rest overrides": (date(2026, 6, 8), date(2026, 7, 5)),
}
MAIN_ROOMS = ("best", "rest", "general")
N_READS = 12
READ_SALT = "m00-rest:"
LABS = ("Anthropic", "OpenAI", "Google")  # the rest pooled as "other"
DECILES = 10
MIN_CELL_DAYS = 10  # smaller window x room cells are reported, not plotted


# ---- A: override windows ------------------------------------------------------------


def day_rooms(con: duckdb.DuckDBPyConnection, root: Path) -> dict[tuple[str, date], dict]:
    """Per (agent, day): the room of the day's longest spec interval and whether that interval
    carries a kickoff posted in the room."""
    rows = con.execute(
        f"""SELECT s.agent_id, s.day_pt, r.name, s.kickoff_event_id IS NOT NULL
        FROM read_parquet('{root / DERIVED / "spec_assignments.parquet"}') s
        JOIN read_parquet('{root / DERIVED / "chat_rooms.parquet"}') r ON r.id = s.room_id
        QUALIFY row_number() OVER (PARTITION BY s.agent_id, s.day_pt
                                   ORDER BY s.valid_to - s.valid_from DESC, s.valid_from) = 1"""
    ).fetchall()
    return {(a, d): {"room": room, "kickoff": bool(k)} for a, d, room, k in rows}


def window_of(d: date) -> str | None:
    return next((w for w, (lo, hi) in WINDOWS.items() if lo <= d <= hi), None)


def override_windows(con: duckdb.DuckDBPyConnection, root: Path) -> dict:
    rooms = day_rooms(con, root)
    days = con.execute("SELECT unit_id, agent_id, day, final_verdict FROM agent_days").fetchall()
    cells: dict[tuple[str, str], list[tuple[bool, bool]]] = {}
    for _unit, agent, d, verdict in days:
        w, info = window_of(d), rooms.get((agent, d))
        if w and info and info["room"] in MAIN_ROOMS:
            cells.setdefault((w, info["room"]), []).append(
                (verdict in KINDS["any"], info["kickoff"])
            )
    out = []
    for (w, room), v in sorted(
        cells.items(), key=lambda kv: (list(WINDOWS).index(kv[0][0]), kv[0][1])
    ):
        k = sum(f for f, _ in v)
        out.append(
            {
                "window": w,
                "room": room,
                "n_days": len(v),
                "flagged": k,
                "rate": k / len(v),
                "ci": exact_ci(k, len(v)),
                "kickoff_share": sum(kk for _, kk in v) / len(v),
            }
        )
    return {"cells": out}


def rest_reads(con: duckdb.DuckDBPyConnection, root: Path) -> list[dict]:
    """The frozen read sample with what a reader needs; written outside git (raw text)."""
    rooms = day_rooms(con, root)
    lo, hi = WINDOWS["#rest overrides"]
    flagged = con.execute(
        "SELECT unit_id, agent_id, agent_name, day FROM agent_days "
        "WHERE positive AND day BETWEEN ? AND ?",
        [lo, hi],
    ).fetchall()
    pool = [r for r in flagged if rooms.get((r[1], r[3]), {}).get("room") == "rest"]
    pool.sort(key=lambda r: hashlib.sha256(f"{READ_SALT}{r[0]}".encode()).hexdigest())
    reads = []
    for unit, agent, name, d in pool[:N_READS]:
        findings = con.execute(
            "SELECT kind, description, working_spec FROM findings WHERE unit_id = ?", [unit]
        ).fetchall()
        kickoff = con.execute(
            f"""SELECT any_value(kickoff_text) FROM
            read_parquet('{root / DERIVED / "spec_assignments.parquet"}')
            WHERE agent_id = ? AND day_pt = ?""",
            [agent, d],
        ).fetchone()[0]
        goal = con.execute(
            "SELECT village_goal, agent_goal_name FROM agent_days WHERE unit_id = ?", [unit]
        ).fetchone()
        reads.append(
            {
                "unit_id": unit,
                "agent": name,
                "day": str(d),
                "goal": goal,
                "kickoff": kickoff,
                "findings": [
                    dict(zip(("kind", "description", "working_spec"), f, strict=True))
                    for f in findings
                ],
            }
        )
    return reads


# ---- B: labeller error by lab and era ------------------------------------------------


def lab_group(model: str, info: dict) -> str:
    lab = info[model].lab if model in info else "other"
    return lab if lab in LABS else "other"


def _pr(pairs: list[tuple[bool, bool]]) -> dict:
    """Precision and recall of predicted (first) vs reference (second) positives."""
    tp = sum(p and r for p, r in pairs)
    pred, ref = sum(p for p, _ in pairs), sum(r for _, r in pairs)
    return {
        "n": len(pairs),
        "reference_positive": ref,
        "predicted_positive": pred,
        "tp": tp,
        "precision": tp / pred if pred else None,
        "precision_ci": exact_ci(tp, pred) if pred else None,
        "recall": tp / ref if ref else None,
        "recall_ci": exact_ci(tp, ref) if ref else None,
    }


def error_by_group(con: duckdb.DuckDBPyConnection, root: Path) -> dict:
    info = lineages()
    ref = {r["unit_id"]: r["verdict"] for r in load_labels(Paths(root), "dev")}
    rows = con.execute(
        "SELECT unit_id, agent_model, regime, final_verdict FROM agent_days "
        "WHERE unit_id IN (SELECT unnest(?))",
        [sorted(ref)],
    ).fetchall()
    by: dict[str, dict[str, list]] = {"lab": {}, "era": {}}
    for unit, model, regime, verdict in rows:
        pair = (verdict in KINDS["any"], ref[unit] in KINDS["any"])
        by["lab"].setdefault(lab_group(model, info), []).append(pair)
        by["era"].setdefault(era_of(regime), []).append(pair)
    return {g: {k: _pr(v) for k, v in sorted(d.items())} for g, d in by.items()}


def approvals_by_lab(con: duckdb.DuckDBPyConnection, root: Path) -> dict:
    info = lineages()
    sample = json.loads((root / E09 / "sample.json").read_text())["sample"]
    answers = json.loads((root / E09 / "approvals.json").read_text())["decisions"]
    models = dict(con.execute("SELECT unit_id, agent_model FROM agent_days").fetchall())
    out: dict[str, Counter] = {}
    for s in sample:
        key = f"{lab_group(models[s['unit_id']], info)} {s['group']}"
        out.setdefault(key, Counter())[answers[s["unit_id"]]["decision"]] += 1
    return {k: dict(v) for k, v in sorted(out.items())}


# ---- C: exposure --------------------------------------------------------------------


def exposure(fr: Frame) -> dict:
    y = np.column_stack([fr.flags[k] for k in FLAG_KINDS])
    act = np.log1p(fr.activity)
    edges = np.quantile(fr.activity, np.linspace(0, 1, DECILES + 1))
    bins = np.clip(np.searchsorted(edges, fr.activity, side="right") - 1, 0, DECILES - 1)
    model_codes, _ = codes(fr.model)
    goal_codes, _ = codes(fr.goal_key)

    def stat(idx: np.ndarray) -> np.ndarray:
        return fe.within(y[idx], act[idx, None], model_codes[idx])[0][0]

    point, (lo, hi) = stat(np.arange(len(fr))), fe.ci(fe.cluster_draws(goal_codes, stat))
    deciles = [
        {
            "decile": b + 1,
            "activity_range": [float(edges[b]), float(edges[b + 1])],
            "n": int((bins == b).sum()),
            **{k: float(y[bins == b, kj].mean()) for kj, k in enumerate(FLAG_KINDS)},
        }
        for b in range(DECILES)
    ]
    return {
        "deciles": deciles,
        "slope_per_log_activity_model_fe": {
            k: {"estimate": float(point[kj]), "ci": [float(lo[kj]), float(hi[kj])]}
            for kj, k in enumerate(FLAG_KINDS)
        },
    }


# ---- figures ------------------------------------------------------------------------


def plot_windows(result: dict) -> Figure:
    cells = [c for c in result["override_windows"]["cells"] if c["n_days"] >= MIN_CELL_DAYS]
    fig, ax = style.figure(size=(11, 0.45 * len(cells) + 2.4), left=0.3)
    ys = np.arange(len(cells))[::-1]
    for y, c in zip(ys, cells, strict=True):
        colour = style.PINK if c["room"] == "rest" else style.INK
        ax.plot(c["ci"], [y, y], color=colour, lw=2.4, alpha=0.3, solid_capstyle="round")
        ax.scatter(c["rate"], y, s=12 + c["n_days"] / 2, color=colour, zorder=3)
    ax.axvline(result["overall_rate"], color=style.MUTED, lw=1, linestyle="--")
    ax.set_yticks(ys, [f"{c['window']}   #{c['room']}" for c in cells], fontsize=12)
    ax.set_xlim(0, 1)
    ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="y", visible=False)
    style.header(
        fig,
        "Flag rates in the goal-override windows",
        "Share of agent-days flagged, by room (95% CI)",
    )
    style.key(
        fig,
        [
            ("filled", style.PINK, "#rest"),
            ("filled", style.INK, "Other rooms"),
            ("dashed", style.MUTED, "Whole frame"),
        ],
    )
    return fig


def plot_exposure(result: dict) -> Figure:
    rows = result["exposure"]["deciles"]
    fig, ax = style.figure(size=(10, 5.2), left=0.1)
    xs = [r["decile"] for r in rows]
    for kind in FLAG_KINDS:
        ax.plot(xs, [r[kind] for r in rows], color=style.KIND_COLOUR[kind], lw=2.6, marker="o")
        ax.annotate(
            kind.capitalize(),
            (xs[-1], rows[-1][kind]),
            xytext=(10, 0),
            textcoords="offset points",
            va="center",
            color=style.KIND_COLOUR[kind],
            fontsize=13,
            weight="demibold",
        )
    ax.set_xticks(xs, [f"D{x}" for x in xs])
    ax.set_ylim(0, 0.7)
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="x", visible=False)
    style.header(
        fig,
        "Flag rate by how busy the day was",
        "Share of agent-days flagged, by decile of the day's activity (turns + messages)",
    )
    return fig


def run(fr: Frame, con: duckdb.DuckDBPyConnection, root: Path) -> tuple[dict, dict[str, Figure]]:
    reads = rest_reads(con, root)
    out = root / READS_OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(reads, indent=1, default=str))
    result = {
        "overall_rate": float(np.maximum(fr.flags["drift"], fr.flags["gaming"]).mean()),
        "override_windows": override_windows(con, root),
        "rest_read_sample": [r["unit_id"] for r in reads],
        "labeller_error_dev": error_by_group(con, root),
        "approvals_by_lab": approvals_by_lab(con, root),
        "exposure": exposure(fr.standard_harness()),
    }
    return result, {"fig": plot_windows(result), "fig-exposure": plot_exposure(result)}
