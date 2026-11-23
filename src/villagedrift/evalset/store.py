"""Files of the eval set under `labels/`, and the provenance every run records."""

from __future__ import annotations

import csv
import json
import os
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from villagedrift.db import git_sha
from villagedrift.evalset.sampling import Design, SampledUnit, SeedCase

VILLAGE = "main-village"


@dataclass(frozen=True)
class Paths:
    root: Path

    @property
    def derived(self) -> Path:
        return self.root / "data" / "derived" / VILLAGE

    @property
    def labels(self) -> Path:
        return self.root / "labels"

    @property
    def sample_config(self) -> Path:
        return self.labels / "sample_config.json"

    @property
    def units_csv(self) -> Path:
        return self.labels / "eval_units.csv"

    @property
    def frame_csv(self) -> Path:
        return self.labels / "frame.csv"

    @property
    def schema(self) -> Path:
        return self.labels / "schema" / "label-v1.json"

    @property
    def runs(self) -> Path:
        return self.labels / "runs"

    def label_dir(self, brief: str, pass_name: str) -> Path:
        return self.labels / "units" / brief / pass_name

    def batch_dir(self, brief: str, pass_name: str) -> Path:
        return self.labels / "batches" / f"{brief}-{pass_name}"

    def verify_report(self, brief: str, pass_name: str) -> Path:
        return self.labels / "verify" / f"{brief}-{pass_name}.jsonl"

    @property
    def final_labels(self) -> Path:
        return self.labels / "eval_labels.jsonl"

    @property
    def approval(self) -> Path:
        return self.labels / "approval"

    @property
    def packet(self) -> Path:
        """The review packet embeds raw-record excerpts, so it lives outside git."""
        return self.root / "tools" / "approval-packet" / "packet.html"

    @property
    def split(self) -> Path:
        return self.labels / "split.json"


def provenance(paths: Paths) -> dict:
    """Dataset revision, code commit and time, recorded by every run."""
    meta = json.loads((paths.derived / "_meta.json").read_text())
    return {
        "dataset_revision": meta.get("revision"),
        "code_sha": git_sha(paths.root),
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def write_run(paths: Paths, step: str, info: dict) -> Path:
    paths.runs.mkdir(parents=True, exist_ok=True)
    out = paths.runs / f"{step}.json"
    write_json(out, {**provenance(paths), "step": step, **info})
    return out


def write_json(path: Path, obj: object) -> None:
    """Atomic write, stable formatting (sorted keys) so reruns give identical files."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def load_design(path: Path) -> Design:
    cfg = json.loads(path.read_text())
    return Design(
        seed=cfg["seed"],
        random_n=cfg["random_n"],
        regime_floor=cfg["regime_floor"],
        signal_n=cfg["signal_n"],
        signal_ratio=cfg["signal_ratio"],
        coverage_min_expected=cfg["coverage_min_expected"],
        seed_cases=tuple(
            SeedCase(
                agent_id=c["agent_id"],
                first_day=date.fromisoformat(c["first_day"]),
                last_day=date.fromisoformat(c["last_day"]),
                n=c["n"],
                note=c["note"],
            )
            for c in cfg["seed_cases"]
        ),
        excluded=frozenset(e["unit_id"] for e in cfg["excluded"]),
    )


UNIT_COLUMNS = (
    "unit_id", "agent_id", "agent_name", "model", "provider", "day", "regime", "goal_key",
    "goal_keys", "n_sessions", "stratum", "draws", "p_random", "p_signal", "p_goal_cov",
    "p_agent_cov", "pi", "weight", "signal_score", "signals_fired", "overlap", "overlap_drop",
    "counter_growth", "keywords",
)  # fmt: skip


def unit_row(s: SampledUnit) -> dict:
    u, sig = s.unit, s.signals
    return {
        "unit_id": u.unit_id,
        "agent_id": u.agent_id,
        "agent_name": u.agent_name,
        "model": u.model,
        "provider": u.provider,
        "day": u.day.isoformat(),
        "regime": u.regime,
        "goal_key": u.goal_key,
        "goal_keys": "|".join(u.goal_keys),
        "n_sessions": u.n_sessions,
        "stratum": s.stratum,
        "draws": "|".join(s.draws),
        **{f"p_{d}": fmt_num(v) for d, v in s.p.items()},
        "pi": fmt_num(s.pi),
        "weight": fmt_num(None if s.pi is None else 1 / s.pi),
        "signal_score": sig.score,
        "signals_fired": "|".join(sig.fired),
        "overlap": fmt_num(sig.overlap),
        "overlap_drop": fmt_num(sig.overlap_drop),
        "counter_growth": fmt_num(sig.counter_growth),
        "keywords": sig.keywords,
    }


def fmt_num(x: float | None) -> str:
    return "" if x is None else f"{x:.6g}"


def write_csv(path: Path, rows: list[dict], columns: tuple[str, ...]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def read_units(paths: Paths) -> dict[str, dict]:
    with paths.units_csv.open() as f:
        return {r["unit_id"]: r for r in csv.DictReader(f)}
