import json

import pyarrow.parquet as pq
import pytest
from conftest import VILLAGE
from village_fixture import write_village

from villagedrift.derive import DERIVED_TABLES, derive


def test_meta_records_every_derived_table(built_root):
    meta = json.loads((built_root / "data" / "derived" / VILLAGE / "_meta.json").read_text())
    assert set(meta["derived"]) == set(DERIVED_TABLES)
    assert all(stats["rows"] > 0 for stats in meta["derived"].values())


def test_rebuild_is_identical(built_root, tmp_path):
    write_village(tmp_path / "data" / "derived" / VILLAGE)
    derive(VILLAGE, tmp_path)
    derive(VILLAGE, tmp_path, DERIVED_TABLES[-1:])  # a partial rebuild is also stable
    for table in DERIVED_TABLES:
        a = pq.read_table(built_root / "data" / "derived" / VILLAGE / f"{table}.parquet")
        b = pq.read_table(tmp_path / "data" / "derived" / VILLAGE / f"{table}.parquet")
        assert a.equals(b), table


def test_unknown_table_rejected(tmp_path):
    with pytest.raises(ValueError, match="unknown derived tables"):
        derive(VILLAGE, tmp_path, ["nope"])
