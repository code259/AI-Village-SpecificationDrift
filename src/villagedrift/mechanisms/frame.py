"""The census agent-days as numpy arrays, with activity counts and model lineage metadata."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field, replace
from datetime import date
from importlib import resources
from pathlib import Path

import duckdb
import numpy as np

from villagedrift.census.trajectories import KINDS
from villagedrift.mechanisms.confounds import nonstandard_harness

ACTIVITY = Path("data") / "derived" / "main-village" / "activity_days.parquet"
LINEAGES_CSV = "model_lineages.csv"
SNAPSHOT = re.compile(r"(20\d{2})-?(\d{2})-?(\d{2})$")  # trailing date in a model string
FLAG_KINDS = ("drift", "gaming")


@dataclass(frozen=True)
class Frame:
    unit_id: np.ndarray
    agent_id: np.ndarray
    model: np.ndarray
    goal_key: np.ndarray
    day: np.ndarray  # datetime64[D]
    flags: dict[str, np.ndarray] = field(repr=False)  # kind -> float 0/1 per day
    activity: np.ndarray = field(repr=False)  # turns + chat messages + Claude Code messages

    def __len__(self) -> int:
        return len(self.unit_id)

    def subset(self, mask: np.ndarray) -> Frame:
        return replace(
            self,
            unit_id=self.unit_id[mask],
            agent_id=self.agent_id[mask],
            model=self.model[mask],
            goal_key=self.goal_key[mask],
            day=self.day[mask],
            flags={k: v[mask] for k, v in self.flags.items()},
            activity=self.activity[mask],
        )

    def standard_harness(self) -> Frame:
        return self.subset(np.array([not nonstandard_harness(m) for m in self.model]))


def load_frame(con: duckdb.DuckDBPyConnection, root: Path) -> Frame:
    rows = con.execute(
        "SELECT a.unit_id, a.agent_id, a.agent_model, a.goal_key, a.day, a.final_verdict, "
        "coalesce(x.n_turns, 0) + coalesce(x.n_chat_messages, 0) + coalesce(x.n_cc_messages, 0) "
        f"FROM agent_days a LEFT JOIN read_parquet('{root / ACTIVITY}') x "
        "ON x.agent_id = a.agent_id AND x.day_pt = a.day ORDER BY a.unit_id"
    ).fetchall()
    cols = list(zip(*rows, strict=True))
    verdicts = np.array(cols[5])
    return Frame(
        unit_id=np.array(cols[0]),
        agent_id=np.array(cols[1]),
        model=np.array(cols[2]),
        goal_key=np.array(cols[3]),
        day=np.array(cols[4], dtype="datetime64[D]"),
        flags={k: np.isin(verdicts, KINDS[k]).astype(float) for k in FLAG_KINDS},
        activity=np.array(cols[6], dtype=float),
    )


@dataclass(frozen=True)
class ModelInfo:
    model: str
    label: str
    lab: str
    lineage: str


def lineages(text: str | None = None) -> dict[str, ModelInfo]:
    if text is None:
        text = resources.files("villagedrift.resources").joinpath(LINEAGES_CSV).read_text()
    return {r["model"]: ModelInfo(**r) for r in csv.DictReader(text.splitlines())}


def snapshot_date(model: str) -> date | None:
    m = SNAPSHOT.search(model)
    return date(int(m[1]), int(m[2]), int(m[3])) if m else None


def codes(values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Integer codes and the sorted unique values they index."""
    uniques, inverse = np.unique(values, return_inverse=True)
    return inverse, uniques
