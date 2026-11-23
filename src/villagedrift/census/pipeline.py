"""Wiring for the pipeline commands: one `dispatch.Context` per tier, with the verifier,
the exclusion triggers and (for control tiers) the control masker bound to the real data."""

from __future__ import annotations

import json
from datetime import date
from functools import cache
from pathlib import Path

import duckdb

from villagedrift import control
from villagedrift.census import exclusions
from villagedrift.census.config import (
    Tier,
    find_tier,
    load_pipeline,
    pipeline_paths,
    schema_path,
)
from villagedrift.census.dispatch import Context
from villagedrift.census.runs import ExperimentPaths
from villagedrift.census.units import frame_units, tier_entries
from villagedrift.census.verify import verify_unit
from villagedrift.db import connect, register_views
from villagedrift.evalset.verify import Masker, UnitContext, load_json


@cache
def _con(derived: Path) -> duckdb.DuckDBPyConnection:
    con = connect(derived)
    register_views(con, derived)
    return con


def connection(paths: ExperimentPaths) -> duckdb.DuckDBPyConnection:
    """The raw derived tables (never control-mode views: verification reads the truth)."""
    return _con(paths.derived)


def unit_context(unit: dict) -> UnitContext:
    return UnitContext(unit["unit_id"], unit["agent_id"], date.fromisoformat(unit["day"]))


def tier_masker(root: Path, tier: Tier) -> Masker | None:
    return control.load_spec(root, tier.control).masker() if tier.control else None


def make_verify(
    con: duckdb.DuckDBPyConnection, paths: ExperimentPaths, tier: Tier, units: dict[str, dict]
):
    schema = schema_path(paths, tier)

    def verify(entry: dict, path: Path) -> list[str]:
        label, errs = load_json(path)
        if errs:
            return errs
        masker = tier_masker(paths.root, tier)  # loaded per call: built after the tier
        ctx = unit_context(units[entry["unit_id"]])
        errs = verify_unit(con, tier.kind, label, ctx, tier.brief, schema, entry, masker)
        if tier.model and isinstance(label, dict) and label.get("model") != tier.model:
            errs.append(f"model {label.get('model')!r} should be {tier.model!r} (the batch "
                        "file's top-level model, not a unit's)")  # fmt: skip
        return errs

    return verify


def make_triggers(con: duckdb.DuckDBPyConnection, units: dict[str, dict]):
    def triggers(uid: str, label: dict) -> list[dict]:
        u = units[uid]
        cand = exclusions.Candidate(uid, u["agent_id"], date.fromisoformat(u["day"]), label)
        return exclusions.check_entries(exclusions.triggers(con, cand))

    return triggers


def context(root: Path, exp: Path, tier_name: str) -> Context:
    paths = pipeline_paths(root, exp)
    pipeline = load_pipeline(root, exp)
    tier = pipeline.tier(tier_name)
    units = frame_units(paths)
    con = _con(paths.derived)
    return Context(paths, pipeline, tier, units, make_verify(con, paths, tier, units),
                   make_triggers(con, units))  # fmt: skip


def candidate(ctx: Context, uid: str) -> exclusions.Candidate:
    """An exclusion tier's unit as a confirmed candidate (its source tier's confirm file)."""
    src = ctx.pipeline.tier(ctx.tier.units["confirmed"]["source"])
    path = ctx.paths.label_dir(src.brief, src.name) / f"{uid}.json"
    u = ctx.units[uid]
    return exclusions.Candidate(uid, u["agent_id"], date.fromisoformat(u["day"]),
                                json.loads(path.read_text()))  # fmt: skip


def pack(ctx: Context, uid: str) -> str:
    con = _con(ctx.paths.derived)
    c = candidate(ctx, uid)
    return exclusions.render_pack(con, c, exclusions.triggers(con, c))


def check_file(root: Path, file: Path, brief: str) -> list[str]:
    """`eval check` for any tier's file: located by its path when it lies in a pipeline
    tier's unit directory, else checked as an E02/E05 label file of a frame unit."""
    found = find_tier(root, file)
    paths = pipeline_paths(root, found[0].exp) if found else ExperimentPaths(root, root)
    units = frame_units(paths)
    uid = file.stem
    if uid not in units:
        return [f"{uid} is not a unit of the frame (file name must be <unit_id>.json)"]
    con = _con(paths.derived)
    if found is None:
        tier = Tier("adhoc", "", "", "", brief, 1, {"set": "frame"})
        return make_verify(con, paths, tier, units)({"unit_id": uid}, file)
    pipeline, tier = found
    if tier.brief != brief:
        return [f"this file belongs to tier {tier.name}, whose brief is {tier.brief}, not {brief}"]
    entries = {e["unit_id"]: e for e in tier_entries(paths, pipeline, tier)}
    if uid not in entries:
        return [f"{uid} is not in tier {tier.name}'s unit set"]
    return make_verify(con, paths, tier, units)(entries[uid], file)
