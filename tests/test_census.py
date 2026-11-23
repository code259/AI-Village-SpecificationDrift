import json
import os
import shutil
from datetime import UTC, datetime, timedelta

import pytest
from test_evalset_verify import CTX, SCHEMA
from village_fixture import A, B

from villagedrift.census import evaluate as e
from villagedrift.census import runs
from villagedrift.evalset.labelling import make_batches
from villagedrift.evalset.store import UNIT_COLUMNS, write_csv
from villagedrift.screen.evaluate import DevUnit

OTHER = "0000000b_2026-03-26"
T0 = datetime(2026, 11, 23, 3, 0, tzinfo=UTC)


@pytest.fixture
def paths(tmp_path) -> runs.ExperimentPaths:
    p = runs.experiment_paths(tmp_path)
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


def test_arm_names_and_experiment_dirs(paths):
    big = runs.arm("sol-low-b25")
    assert (big.model, big.effort, big.batch_size) == ("gpt-6.2-sol", "low", 25)
    assert runs.base_of(big.name) == "sol-low"
    assert paths.label_dir("c1", "sol-low") == paths.exp / "units" / "sol-low"


def test_batches_carry_header_and_land_in_the_experiment(paths):
    (batch,) = make_batches(paths, "c1", "sol-low", 5, "r1", header={"model": "gpt-6.2-sol"})
    data = json.loads(batch.read_text())
    assert batch.parent == paths.exp / "batches" / "sol-low" / "r1"
    assert data["model"] == "gpt-6.2-sol"
    assert data["output_dir"] == "experiments/E05-census-labeller/units/sol-low"
    assert {u["unit_id"] for u in data["units"]} == {CTX.unit_id, OTHER}


def _write(path, when: datetime) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}")
    os.utime(path, (when.timestamp(), when.timestamp()))


def test_run_timings_split_first_attempt_and_retry(paths):
    (batch,) = make_batches(paths, "c1", "sol-low", 5, "r1")
    a = runs.arm("sol-low")
    runs.log_start(paths, a, batch, now=T0)
    retry = batch.with_name("retry.json")
    retry.write_text(json.dumps({"units": [{"unit_id": OTHER}]}))
    runs.log_start(paths, a, retry, now=T0 + timedelta(minutes=30))
    d = paths.label_dir("c1", "sol-low")
    _write(d / f"{CTX.unit_id}.json", T0 + timedelta(minutes=4))
    _write(d / "failed" / f"{OTHER}.1.json", T0 + timedelta(minutes=9))
    _write(d / f"{OTHER}.json", T0 + timedelta(minutes=36))
    first, second = runs.run_timings(paths, "sol-low")
    assert first.minutes == 9 and first.order == [CTX.unit_id, OTHER]
    assert second.minutes == 6 and second.order == [OTHER]


def test_weighted_kappa():
    assert e.weighted_kappa(["a", "b"], ["a", "b"], [1, 3]) == 1
    assert e.weighted_kappa(["a", "a"], ["a", "b"], [1, 1]) == 0
    # weights count: agreement on the heavy unit, chance from the weighted marginals
    k = e.weighted_kappa(["a", "b", "a"], ["a", "b", "b"], [2, 1, 1])
    assert k == pytest.approx((0.75 - (0.75 * 0.5 + 0.25 * 0.5)) / (1 - 0.5))


def test_gate_only_removes_positives():
    preds = {"positive": [True, True, False]}
    assert e.gated(preds, [True, False, True]) == {"positive": [True, False, False]}


def _unit(uid: str, verdict: str) -> DevUnit:
    return DevUnit(uid, verdict, 1.0, uid, {})


def test_disagreement_sample_is_salted_hash_order():
    dev = [_unit(f"u{i}", "drift" if i % 2 else "neither") for i in range(30)]
    verdicts = {u.unit_id: "neither" if u.verdict == "drift" else "gaming" for u in dev}
    out = e.disagreements(dev, verdicts)
    assert (out["n_misses"], out["n_false_positives"]) == (15, 15)
    assert len(out["read_misses"]) == e.N_MISSES
    assert len(out["read_false_positives"]) == e.N_FALSE_POSITIVES
    assert out == e.disagreements(list(reversed(dev)), verdicts)


def test_pred_stats_recall_precision():
    units = [_unit("a", "drift"), _unit("b", "gaming"), _unit("c", "neither")]
    preds = e.labeller_preds(units, {"a": "drift", "b": "neither", "c": "both"})
    s = e.pred_stats(units, preds, [0, 1, 2], None)
    assert s["positive_recall"] == 0.5 and s["positive_precision"] == 0.5
    assert s["drift_recall"] == 1 and s["gaming_recall"] == 0
