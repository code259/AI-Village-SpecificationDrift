import json
import shutil
from pathlib import Path

import pytest
from test_evalset_verify import CTX, SCHEMA, drift_label
from village_fixture import A, B

from villagedrift.evalset.labelling import (
    MAX_ATTEMPTS,
    failed_attempts,
    finalize,
    label_path,
    make_batches,
    pending_units,
    relabel_subset,
    verify_pass,
)
from villagedrift.evalset.store import UNIT_COLUMNS, Paths, write_csv

OTHER = "0000000b_2026-03-26"


@pytest.fixture
def paths(tmp_path) -> Paths:
    p = Paths(tmp_path)
    (p.labels / "schema").mkdir(parents=True)
    shutil.copy(SCHEMA, p.schema)
    rows = []
    for uid, agent in ((CTX.unit_id, A), (OTHER, B)):
        row = dict.fromkeys(UNIT_COLUMNS, "")
        row.update(unit_id=uid, agent_id=agent, agent_name=agent, model="m", day="2026-03-26",
                   regime="R4", goal_key="g", stratum="random", pi="0.5", weight="2")  # fmt: skip
        rows.append(row)
    write_csv(p.units_csv, rows, UNIT_COLUMNS)
    return p


def write_label(paths: Paths, uid: str, label: dict) -> Path:
    path = label_path(paths, "v1", "main", uid)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(label))
    return path


def test_batches_skip_labelled_units_and_carry_previous_errors(paths, con):
    write_label(paths, CTX.unit_id, drift_label())
    write_label(paths, OTHER, {"broken": True})
    verify_pass(con, paths, "v1", "main", quarantine=True)
    assert [u["unit_id"] for u in pending_units(paths, "v1", "main")] == [OTHER]
    (batch,) = make_batches(paths, "v1", "main", size=5, round_name="r1")
    entry = json.loads(batch.read_text())["units"][0]
    assert entry["unit_id"] == OTHER and entry["previous_errors"][0]


def test_verify_quarantines_failures_and_counts_attempts(paths, con):
    write_label(paths, CTX.unit_id, drift_label())
    write_label(paths, OTHER, {"broken": True})
    results = {r.unit_id: r.ok for r in verify_pass(con, paths, "v1", "main", quarantine=True)}
    assert results == {CTX.unit_id: True, OTHER: False}
    assert not label_path(paths, "v1", "main", OTHER).exists()
    assert len(failed_attempts(paths, "v1", "main", OTHER)) == 1
    report = paths.verify_report("v1", "main").read_text().splitlines()
    assert len(report) == 2


def test_finalize_refuses_pending_then_fails_closed(paths, con):
    write_label(paths, CTX.unit_id, drift_label())
    with pytest.raises(RuntimeError, match="not labelled yet"):
        finalize(con, paths, "v1", "main")
    for _ in range(MAX_ATTEMPTS):
        write_label(paths, OTHER, {"broken": True})
        verify_pass(con, paths, "v1", "main", quarantine=True)
    assert pending_units(paths, "v1", "main") == []
    rows = {r["unit_id"]: r for r in finalize(con, paths, "v1", "main")}
    assert rows[CTX.unit_id]["status"] == "verified" and rows[CTX.unit_id]["verdict"] == "drift"
    assert rows[OTHER]["status"] == "fail_closed" and rows[OTHER]["verdict"] == "cant_tell"
    assert len(rows[OTHER]["label"]["failed_attempt_errors"]) == MAX_ATTEMPTS


def test_relabel_subset_takes_positives_first_then_fills():
    rows = [{"unit_id": f"p{i}", "status": "verified", "verdict": "drift"} for i in range(5)]
    rows += [{"unit_id": f"n{i}", "status": "verified", "verdict": "neither"} for i in range(20)]
    rows += [{"unit_id": "f", "status": "fail_closed", "verdict": "cant_tell"}]
    chosen = relabel_subset(rows, n=10, max_positive=3)
    assert len(chosen) == 10 and "f" not in chosen
    assert sum(c.startswith("p") for c in chosen) == 3
    assert chosen == relabel_subset(list(reversed(rows)), n=10, max_positive=3)
