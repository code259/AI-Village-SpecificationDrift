"""Labelling bookkeeping: batches for the labelling subagents, verification rounds, and the
fail-closed final label set.

Label files live at `labels/units/<brief>/<pass>/<unit_id>.json`, one per unit, so runs are
resumable: a unit with a file is never re-batched. A file that fails verification is moved
to `failed/<unit_id>.<attempt>.json` (with its errors beside it) and the unit is batched
again with those errors attached. After `MAX_ATTEMPTS` failures the unit's final label is a
code-written `cant_tell` marked `fail_closed`.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import date
from pathlib import Path

import duckdb

from villagedrift.evalset.sampling import uniform
from villagedrift.evalset.store import Paths, read_units, write_json
from villagedrift.evalset.verify import Result, UnitContext, verify_file

MAX_ATTEMPTS = 2
BATCH_SEED = 7
RELABEL_SEED = 17
POSITIVE_VERDICTS = frozenset({"drift", "gaming", "both"})
UNIT_FIELDS = ("unit_id", "agent_id", "agent_name", "model", "day", "regime", "goal_key")


def context(unit: dict) -> UnitContext:
    return UnitContext(unit["unit_id"], unit["agent_id"], date.fromisoformat(unit["day"]))


def label_path(paths: Paths, brief: str, pass_name: str, uid: str) -> Path:
    return paths.label_dir(brief, pass_name) / f"{uid}.json"


def failed_attempts(paths: Paths, brief: str, pass_name: str, uid: str) -> list[Path]:
    failed = paths.label_dir(brief, pass_name) / "failed"
    return sorted(failed.glob(f"{uid}.*.errors.json"))


def pending_units(
    paths: Paths, brief: str, pass_name: str, subset: list[str] | None = None
) -> list[dict]:
    units = read_units(paths)
    ids = subset if subset is not None else sorted(units)
    return [
        units[uid] for uid in ids
        if not label_path(paths, brief, pass_name, uid).exists()
        and len(failed_attempts(paths, brief, pass_name, uid)) < MAX_ATTEMPTS
    ]  # fmt: skip


def make_batches(
    paths: Paths, brief: str, pass_name: str, size: int, round_name: str,
    subset: list[str] | None = None, header: dict | None = None,
) -> list[Path]:  # fmt: skip
    """Write batch files for every pending unit, shuffled (seeded) so a batch mixes agents
    and regimes. Each entry carries the errors of earlier failed attempts, if any. `header`
    adds fields to every batch file (e.g. the model the labeller must record)."""
    pending = pending_units(paths, brief, pass_name, subset)
    pending.sort(key=lambda u: uniform(BATCH_SEED, round_name, u["unit_id"]))
    out_dir = paths.batch_dir(brief, pass_name) / round_name
    written = []
    for n, start in enumerate(range(0, len(pending), size), start=1):
        entries = []
        for u in pending[start : start + size]:
            errors = [
                json.loads(p.read_text())["errors"]
                for p in failed_attempts(paths, brief, pass_name, u["unit_id"])
            ]
            entries.append({**{k: u[k] for k in UNIT_FIELDS}, "previous_errors": errors})
        path = out_dir / f"batch-{n:03d}.json"
        write_json(path, {
            "brief": brief,
            "pass": pass_name,
            "output_dir": str(paths.label_dir(brief, pass_name).relative_to(paths.root)),
            **(header or {}),
            "units": entries,
        })  # fmt: skip
        written.append(path)
    return written


def verify_pass(
    con: duckdb.DuckDBPyConnection, paths: Paths, brief: str, pass_name: str, quarantine: bool
) -> list[Result]:
    """Verify every label file of a pass; write the report; optionally move failures aside."""
    units = read_units(paths)
    results = []
    for path in sorted(paths.label_dir(brief, pass_name).glob("*.json")):
        uid = path.stem
        if uid not in units:
            results.append(Result(uid, [f"{uid} is not an eval unit"]))
            continue
        result = verify_file(con, path, context(units[uid]), brief, paths.schema)
        results.append(result)
        if quarantine and not result.ok:
            quarantine_file(paths, brief, pass_name, path, result)
    report = paths.verify_report(brief, pass_name)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("".join(
        json.dumps({"unit_id": r.unit_id, "ok": r.ok, "errors": r.errors}) + "\n" for r in results
    ))  # fmt: skip
    return results


def quarantine_file(paths: Paths, brief: str, pass_name: str, path: Path, result: Result) -> None:
    attempt = len(failed_attempts(paths, brief, pass_name, result.unit_id)) + 1
    failed = paths.label_dir(brief, pass_name) / "failed"
    failed.mkdir(parents=True, exist_ok=True)
    os.replace(path, failed / f"{result.unit_id}.{attempt}.json")
    write_json(failed / f"{result.unit_id}.{attempt}.errors.json", {"errors": result.errors})


def finalize(
    con: duckdb.DuckDBPyConnection, paths: Paths, brief: str, pass_name: str
) -> list[dict]:
    """One row per eval unit: its verified label, or a fail-closed `cant_tell`. Refuses to
    run while any unit is still pending or any label fails verification."""
    units = read_units(paths)
    rows, problems = [], []
    for uid, unit in sorted(units.items()):
        path = label_path(paths, brief, pass_name, uid)
        meta = {
            k: unit[k]
            for k in ("unit_id", "agent_id", "agent_name", "provider", "day", "regime",
                      "goal_key", "goal_keys", "stratum", "pi", "weight")
        }  # fmt: skip
        if path.exists():
            result = verify_file(con, path, context(unit), brief, paths.schema)
            if not result.ok:
                problems.append(f"{uid}: label fails verification")
                continue
            label = json.loads(path.read_text())
            rows.append({**meta, "status": "verified", "verdict": label["verdict"],
                         "label_file": str(path.relative_to(paths.root)),
                         "label_sha256": _sha256(path), "label": label})  # fmt: skip
        elif len(failures := failed_attempts(paths, brief, pass_name, uid)) >= MAX_ATTEMPTS:
            errors = [json.loads(p.read_text())["errors"] for p in failures]
            rows.append({**meta, "status": "fail_closed", "verdict": "cant_tell",
                         "label_file": None, "label_sha256": None,
                         "label": {"failed_attempt_errors": errors}})  # fmt: skip
        else:
            problems.append(f"{uid}: not labelled yet")
    if problems:
        raise RuntimeError(f"cannot finalize {len(problems)} units: {problems[:5]}")
    return rows


def relabel_subset(rows: list[dict], n: int, max_positive: int) -> list[str]:
    """Units for the noise relabel: verified positives (up to `max_positive`, by hash order),
    then other verified units by hash order up to `n` in total."""
    verified = [r for r in rows if r["status"] == "verified"]
    verified.sort(key=lambda r: uniform(RELABEL_SEED, "relabel", r["unit_id"]))
    positives = [r["unit_id"] for r in verified if r["verdict"] in POSITIVE_VERDICTS]
    others = [r["unit_id"] for r in verified if r["verdict"] not in POSITIVE_VERDICTS]
    chosen = positives[:max_positive]
    return sorted(chosen + others[: n - len(chosen)])


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows))
    os.replace(tmp, path)


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
