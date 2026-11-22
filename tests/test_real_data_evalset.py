"""Smoke tests of the eval set on the real derived data (local only; skipped when absent)."""

import csv
import hashlib
import json
from datetime import date
from pathlib import Path

import duckdb
import pytest

from villagedrift.db import register_views
from villagedrift.evalset.split import group_units, load_split
from villagedrift.evalset.store import Paths
from villagedrift.evalset.verify import UnitContext, check_ref

ROOT = Path(__file__).resolve().parents[1]
DERIVED = ROOT / "data" / "derived" / "main-village"
LABELS = ROOT / "labels"
GEMINI_38_FLASH = "abc0c662-e2a0-4955-8d8c-34c8adece988"

pytestmark = [
    pytest.mark.real_data,
    pytest.mark.skipif(not (DERIVED / "spec_assignments.parquet").exists(),
                       reason="real derived tables not built"),
]  # fmt: skip


@pytest.fixture(scope="module")
def real():
    con = duckdb.connect()
    register_views(con, DERIVED)
    return con


def read_csv(path: Path) -> list[dict]:
    with path.open() as f:
        return list(csv.DictReader(f))


def test_guide_examples_resolve_to_raw_records(real):
    agents = {r[0][:8]: r[0] for r in real.execute("SELECT id FROM agents").fetchall()}
    for ex in json.loads((LABELS / "guide_examples.json").read_text()):
        prefix, day = ex["unit_id"].split("_")
        ctx = UnitContext(ex["unit_id"], agents[prefix], date.fromisoformat(day))
        for ref in ex["refs"]:
            _, errors = check_ref(real, ctx, ref, ref["role"], ex["exclusion"])
            assert errors == [], (ex["exclusion"], ref, errors)


def test_eval_units_agree_with_the_frame_and_the_design(real):
    units = read_csv(LABELS / "eval_units.csv")
    frame = {r["unit_id"]: r for r in read_csv(LABELS / "frame.csv")}
    config = json.loads((LABELS / "sample_config.json").read_text())
    excluded = {e["unit_id"] for e in config["excluded"]}
    n_frame = real.execute("SELECT count(*) FROM activity_days").fetchone()[0]
    assert len(frame) == n_frame
    assert not excluded & {u["unit_id"] for u in units}
    assert all(frame[uid]["excluded"] == "True" for uid in excluded)
    for u in units:
        if u["stratum"] == "seed":
            assert u["pi"] == "" and u["agent_id"] == GEMINI_38_FLASH
        else:
            assert u["pi"] == frame[u["unit_id"]]["pi"] and float(u["pi"]) > 0
    agents = real.execute("SELECT count(DISTINCT agent_id) FROM activity_days").fetchone()[0]
    assert len({u["agent_id"] for u in units}) == agents


def test_final_labels_match_their_files():
    final = LABELS / "eval_labels.jsonl"
    if not final.exists():
        pytest.skip("labels not finalized yet")
    for line in final.read_text().splitlines():
        row = json.loads(line)
        if row["status"] == "verified":
            data = (ROOT / row["label_file"]).read_bytes()
            assert hashlib.sha256(data).hexdigest() == row["label_sha256"]
            assert json.loads(data) == row["label"]


def test_frozen_split_is_intact_and_keeps_episodes_whole():
    if not (LABELS / "split.json").exists():
        pytest.skip("split not frozen yet")
    split = load_split(Paths(ROOT))  # raises if the hash does not match
    rows = [json.loads(line) for line in (LABELS / "eval_labels.jsonl").read_text().splitlines()]
    dev, test = set(split["dev"]), set(split["test"])
    assert not dev & test and dev | test == {r["unit_id"] for r in rows}
    groups = group_units(rows)
    side = {}
    for r in rows:
        s = "dev" if r["unit_id"] in dev else "test"
        assert side.setdefault(groups[r["unit_id"]], s) == s
        if r["stratum"] == "seed":
            assert s == "dev"
