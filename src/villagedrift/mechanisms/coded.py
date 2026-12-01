"""Census findings with their M00 codes (final, strict and lenient positives) and position in the
goal run, shared by mechanisms 1, 2, 4 and 6; plus share and estimate helpers."""

from __future__ import annotations

from pathlib import Path

import duckdb
import numpy as np

from villagedrift.mechanisms import fe
from villagedrift.mechanisms.finding_codes import ATTRIBUTES, POSITIVE, load_final
from villagedrift.mechanisms.frame import codes
from villagedrift.mechanisms.runs import load_runs

BOUNDS = ("strict", "lenient")


def load_coded(con: duckdb.DuckDBPyConnection, root: Path) -> list[dict]:
    """One row per coded finding (standard harnesses), with its run and index in the run."""
    final = load_final(root)
    position = {u: (r, i) for r in load_runs(con) for i, u in enumerate(r["units"])}
    rows = []
    for fid, kind, unit, agent, model, day, goal, evidence in con.execute(
        "SELECT finding_id, kind, unit_id, agent_id, agent_model, day, goal_key, evidence "
        "FROM findings ORDER BY finding_id"
    ).fetchall():
        if fid not in final:
            continue
        c = final[fid]
        run, i = position.get(unit, (None, None))
        rows.append(
            {
                "finding_id": fid,
                "kind": kind,
                "unit_id": unit,
                "agent": agent,
                "model": model,
                "day": day,
                "goal": goal,
                "evidence": evidence,
                "run": run,
                "i": i,
                "code": c["final"],
                "pos": {a: c["final"][a] == POSITIVE[a] for a in ATTRIBUTES},
                **{b: c[b] for b in BOUNDS},
            }
        )
    return rows


def est(point: float, lo: float, hi: float) -> dict:
    return {"estimate": _f(point), "ci": [_f(lo), _f(hi)]}


def _f(x: float) -> float | None:
    return None if np.isnan(x) else float(x)


def estimates(names: tuple[str, ...], point: np.ndarray, draws: np.ndarray) -> dict:
    lo, hi = fe.ci(draws)
    return {n: est(point[i], lo[i], hi[i]) for i, n in enumerate(names)}


def share(rows: list[dict], attr: str) -> dict:
    """Positive share with a goal-cluster CI, and the strict / lenient bounds."""
    y = np.array([float(r["pos"][attr]) for r in rows])
    goals = codes(np.array([r["goal"] for r in rows]))[0]
    lo, hi = fe.ci(fe.cluster_draws(goals, lambda idx: np.array([y[idx].mean()])))
    return {
        "n": len(rows),
        "n_positive": int(y.sum()),
        "n_unclear": sum(r["code"][attr] == "unclear" for r in rows),
        **est(y.mean(), lo[0], hi[0]),
        **{b: float(np.mean([r[b][attr] for r in rows])) for b in BOUNDS},
    }


def of_kind(rows: list[dict], kind: str) -> list[dict]:
    return [r for r in rows if r["kind"] == kind]
