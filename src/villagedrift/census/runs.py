"""E05 census-labeller runs: arms, batch files, the run log, timing and integrity checks.

An arm's label files live at `experiments/E05-census-labeller/units/<arm>/`. The E02
bookkeeping (batches, quarantine, retry, fail-closed) runs unchanged on that directory
through `ExperimentPaths`.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from villagedrift.evalset.labelling import read_jsonl
from villagedrift.evalset.store import Paths, write_json

EXPERIMENT = Path("experiments/E05-census-labeller")
BRIEF = "c1"
BRIEF_FILE = "labels/prompts/census_brief_c1.md"
BIG_BATCH = 25  # the batch-size arm, run on the chosen config
BIG_SUFFIX = "-b25"


@dataclass(frozen=True)
class Arm:
    name: str
    model: str
    effort: str
    batch_size: int


BASE_ARMS = {
    a.name: a
    for a in (
        Arm("terra-medium", "gpt-6.1-terra", "medium", 5),
        Arm("sol-low", "gpt-6.2-sol", "low", 5),
        Arm("sol-medium", "gpt-6.2-sol", "medium", 5),
    )
}


def arm(name: str) -> Arm:
    """A base arm, or `<base>-b25`: the same config at batch size 25."""
    if name.endswith(BIG_SUFFIX):
        base = BASE_ARMS[name.removesuffix(BIG_SUFFIX)]
        return Arm(name, base.model, base.effort, BIG_BATCH)
    return BASE_ARMS[name]


def base_of(name: str) -> str:
    return name.removesuffix(BIG_SUFFIX)


@dataclass(frozen=True)
class ExperimentPaths(Paths):
    """E02 paths with label, batch and verify files redirected into the experiment."""

    exp: Path

    def label_dir(self, brief: str, pass_name: str) -> Path:
        return self.exp / "units" / pass_name

    def batch_dir(self, brief: str, pass_name: str) -> Path:
        return self.exp / "batches" / pass_name

    def verify_report(self, brief: str, pass_name: str) -> Path:
        return self.exp / "verify" / f"{pass_name}.jsonl"

    @property
    def run_log(self) -> Path:
        return self.exp / "runs.jsonl"


def experiment_paths(root: Path) -> ExperimentPaths:
    return ExperimentPaths(root, root / EXPERIMENT)


def task_text(paths: ExperimentPaths, batch: Path) -> str:
    """The whole task a labelling subagent gets, as in E02: the brief and its batch file."""
    rel = batch.relative_to(paths.root)
    return (
        f"You are a labelling subagent working in the repository at {paths.root}. "
        f"Read `{BRIEF_FILE}` and follow it exactly. Your batch file is `{rel}`."
    )


def log_start(paths: ExperimentPaths, a: Arm, batch: Path, now: datetime | None = None) -> dict:
    """Append a run's start to the run log, just before it is delegated."""
    units = [u["unit_id"] for u in json.loads(batch.read_text())["units"]]
    row = {
        "started_at": (now or datetime.now(UTC)).isoformat(timespec="seconds"),
        "arm": a.name,
        "model": a.model,
        "reasoning_effort": a.effort,
        "brief": BRIEF,
        "batch": str(batch.relative_to(paths.root)),
        "units": units,
    }
    paths.run_log.parent.mkdir(parents=True, exist_ok=True)
    with paths.run_log.open("a") as f:
        f.write(json.dumps(row) + "\n")
    return row


def _attempt_files(paths: ExperimentPaths, arm_name: str, uid: str) -> list[Path]:
    """Every label file written for a unit: the current one and quarantined attempts."""
    d = paths.label_dir(BRIEF, arm_name)
    current = [d / f"{uid}.json"] if (d / f"{uid}.json").exists() else []
    failed = (d / "failed").glob(f"{uid}.*.json")
    return current + [p for p in failed if not p.name.endswith(".errors.json")]


@dataclass(frozen=True)
class RunTiming:
    arm: str
    started_at: datetime
    finished_at: datetime | None  # latest label file written by the run
    order: list[str]  # unit ids in the order their files were written

    @property
    def minutes(self) -> float | None:
        if self.finished_at is None:
            return None
        return (self.finished_at - self.started_at).total_seconds() / 60


def run_timings(paths: ExperimentPaths, arm_name: str) -> list[RunTiming]:
    """Per run: the label files written between its start and the unit's next run start
    (retries are separate runs), by mtime. Quarantining keeps mtimes (os.replace)."""
    runs = [r for r in read_jsonl(paths.run_log) if r["arm"] == arm_name]
    starts: dict[str, list[datetime]] = {}
    for r in runs:
        for uid in r["units"]:
            starts.setdefault(uid, []).append(datetime.fromisoformat(r["started_at"]))
    out = []
    for r in runs:
        start = datetime.fromisoformat(r["started_at"])
        written: dict[str, datetime] = {}
        for uid in r["units"]:
            later = [s for s in starts[uid] if s > start]
            end = min(later) if later else None
            for p in _attempt_files(paths, arm_name, uid):
                t = datetime.fromtimestamp(p.stat().st_mtime, UTC)
                if t >= start and (end is None or t < end):
                    written[uid] = min(t, written.get(uid, t))
        order = sorted(written, key=written.__getitem__)
        out.append(RunTiming(arm_name, start, max(written.values(), default=None), order))
    return out


def snapshot(paths: Paths) -> dict[str, list[float]]:
    """Size and mtime of every derived Parquet file."""
    return {
        str(p.relative_to(paths.root)): [p.stat().st_size, p.stat().st_mtime]
        for p in sorted(paths.derived.rglob("*.parquet"))
    }


def integrity_problems(paths: ExperimentPaths) -> list[str]:
    """Derived data unchanged since the baseline snapshot, and git changes only in the
    experiment's output directories (units, batches, verify, results, run logs, candidate
    sets, status, controls)."""
    base_file = paths.exp / "integrity_baseline.json"
    if not base_file.exists():
        write_json(base_file, snapshot(paths))
    base = json.loads(base_file.read_text())
    now = snapshot(paths)
    problems = [f"derived file changed: {k}" for k, v in now.items() if base.get(k) != v]
    problems += [f"derived file missing: {k}" for k in base.keys() - now.keys()]
    allowed = tuple(
        str((paths.exp / d).relative_to(paths.root))
        for d in (
            "units",
            "batches",
            "verify",
            "results",
            "runs",
            "candidates",
            "status.json",
            "controls",
            "integrity_baseline.json",
        )
    )
    status = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=paths.root, capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    for line in status.splitlines():
        path = line[3:]
        if not path.startswith(allowed):
            problems.append(f"unexpected change: {line}")
    return problems
