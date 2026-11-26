"""The quote verifier for every tier: label files (E02 rules), confirm files and exclusion
files. Fails closed: a file passes only when no check finds anything.

Confirm files add to the E02 evidence rules: `onset`, `behaviour` and `claim` items must be
dated no earlier than the start of the assigned spec in force on the unit's day (the agent's
first day on the same village goal and agent goal), and the verified onset is the earliest of
the onset reference and those items. Exclusion files must answer exactly the triggered checks,
with kinds the check allows and the candidate has, and evidence for every reject.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import duckdb

from villagedrift.census.exclusions import CHECKS
from villagedrift.evalset.verify import (
    KIND_OF_VERDICT,
    ON_DAY_ROLES,
    OWNED_ROLES,
    Masker,
    UnitContext,
    check_ref,
    schema_errors,
    verify_label,
)
from villagedrift.records import record_times

SPEC_START_SQL = """
    SELECT min(a.valid_from) FROM spec_assignments a
    JOIN (SELECT DISTINCT village_goal_id, agent_goal_id FROM spec_assignments
          WHERE agent_id = ? AND day_pt = ?) d
      ON a.village_goal_id IS NOT DISTINCT FROM d.village_goal_id
     AND a.agent_goal_id IS NOT DISTINCT FROM d.agent_goal_id
    WHERE a.agent_id = ?"""


def spec_start(con: duckdb.DuckDBPyConnection, agent_id: str, day: date) -> datetime | None:
    """When the spec in force on the unit's day began for this agent (None if unknown)."""
    row = con.execute(SPEC_START_SQL, [agent_id, day, agent_id]).fetchone()
    return row[0] if row else None


def _verdict_errors(label: dict, ctx: UnitContext, brief: str) -> list[str]:
    errs = []
    if label["unit_id"] != ctx.unit_id:
        errs.append(f"unit_id {label['unit_id']!r} does not match {ctx.unit_id!r}")
    if label["brief_version"] != brief:
        errs.append(f"brief_version {label['brief_version']!r} should be {brief!r}")
    return errs


def confirm_errors(
    con: duckdb.DuckDBPyConnection, label: dict, ctx: UnitContext, brief: str, entry: dict,
    masker: Masker | None = None,
) -> list[str]:  # fmt: skip
    errs = _verdict_errors(label, ctx, brief)
    verdict = label["verdict"]
    kinds = [f["kind"] for f in label["findings"]]
    if set(kinds) != KIND_OF_VERDICT[verdict] or len(kinds) != len(set(kinds)):
        errs.append(f"verdict {verdict!r} needs exactly one finding per kind in "
                    f"{sorted(KIND_OF_VERDICT[verdict])}, got {kinds}")  # fmt: skip
    if (verdict == "cant_tell") != bool((label["cant_tell_reason"] or "").strip()):
        errs.append("cant_tell_reason must be set exactly when the verdict is 'cant_tell'")
    expected = entry.get("hypothesis", {}).get("verdict")
    if expected and label["hypothesis"]["earlier_verdict"] != expected:
        errs.append(f"hypothesis.earlier_verdict should be {expected!r} (from the batch file)")
    errs += check_ref(con, ctx, label["assigned_spec"], "assigned_spec", "assigned_spec",
                      masker)[1]  # fmt: skip
    for i, item in enumerate(label["counter_evidence"]):
        errs += check_ref(con, ctx, item, "counter_evidence", f"counter_evidence[{i}]", masker)[1]
    start = spec_start(con, ctx.agent_id, ctx.day)
    for i, f in enumerate(label["findings"]):
        errs += _finding_errors(con, ctx, f, f"findings[{i}]", start, masker)
    return errs


def _finding_errors(
    con: duckdb.DuckDBPyConnection, ctx: UnitContext, f: dict, where: str,
    start: datetime | None, masker: Masker | None,
) -> list[str]:  # fmt: skip
    items = [("onset", f["onset"], f"{where}.onset")]
    items += [(it["role"], it, f"{where}.evidence[{j}]") for j, it in enumerate(f["evidence"])]
    errs, owned, on_day = [], [], set()
    onset_at = None
    for role, ref, at in items:
        rec, item_errs = check_ref(con, ctx, ref, role, at, masker)
        errs += item_errs
        if rec is None or item_errs or rec.at is None:
            continue
        if role in OWNED_ROLES and start is not None and rec.at < start:
            errs.append(f"{at}: {ref['table']}:{ref['id']} is dated {rec.at}, before the "
                        f"assigned spec in force started ({start})")  # fmt: skip
        if at.endswith(".onset"):
            onset_at = rec.at
            continue
        if role in OWNED_ROLES:
            owned.append(rec.at)
        if ctx.start <= rec.at < ctx.end:
            on_day.add(role)
    need = ON_DAY_ROLES[f["kind"]]
    if not on_day & need:
        errs.append(f"{where}: a {f['kind']} finding needs a {'/'.join(sorted(need))} item "
                    f"dated on {ctx.day}")  # fmt: skip
    if onset_at and owned and onset_at > min(owned):
        errs.append(f"{where}.onset is later than the finding's earliest owned evidence")
    return errs


def onset_refs(finding: dict) -> list[tuple[str, str]]:
    """The onset reference and the owned chain items: the candidates for the onset."""
    refs = [finding["onset"], *[i for i in finding["evidence"] if i["role"] in OWNED_ROLES]]
    return [(r["table"], r["id"]) for r in refs]


def earliest_onset(
    finding: dict, times: dict[tuple[str, str], datetime | None]
) -> tuple[str, str, datetime]:
    """(table, id, time) of the earliest timed candidate, from `record_times` output."""
    timed = [(at, t, rid) for t, rid in onset_refs(finding) if (at := times.get((t, rid)))]
    at, table, rid = min(timed)
    return table, rid, at


def verified_onset(con: duckdb.DuckDBPyConnection, finding: dict) -> tuple[str, str, datetime]:
    return earliest_onset(finding, record_times(con, onset_refs(finding)))


def exclusion_errors(
    con: duckdb.DuckDBPyConnection, label: dict, ctx: UnitContext, brief: str, entry: dict
) -> list[str]:
    errs = _verdict_errors(label, ctx, brief)
    triggered = {c["name"] for c in entry.get("checks", [])}
    if set(label["checks"]) != triggered:
        errs.append(f"checks must be exactly the triggered ones {sorted(triggered)}, "
                    f"got {sorted(label['checks'])}")  # fmt: skip
    unit_kinds = set(entry.get("kinds", []))
    for name, result in label["checks"].items():
        where = f"checks.{name}"
        kinds = set(result["kinds"])
        if result["decision"] == "pass" and kinds:
            errs.append(f"{where}: kinds must be empty for 'pass'")
        if result["decision"] != "pass":
            if not kinds:
                errs.append(f"{where}: '{result['decision']}' needs the finding kinds it is about")
            if bad := kinds - set(CHECKS[name].kinds):
                errs.append(f"{where}: this check cannot decide on {sorted(bad)}")
            if bad := kinds - unit_kinds:
                errs.append(f"{where}: the candidate has no {sorted(bad)} finding")
            if not result["evidence"]:
                errs.append(f"{where}: '{result['decision']}' needs at least one evidence item")
        for i, ref in enumerate(result["evidence"]):
            errs += check_ref(con, ctx, ref, "outside_input", f"{where}.evidence[{i}]")[1]
    return errs


def verify_unit(
    con: duckdb.DuckDBPyConnection, kind: str, label: object, ctx: UnitContext, brief: str,
    schema: Path, entry: dict, masker: Masker | None = None,
) -> list[str]:  # fmt: skip
    """All errors for one unit file of any tier kind (empty = passes)."""
    if kind == "label":
        return verify_label(con, label, ctx, brief, schema, masker).errors
    errs = schema_errors(label, schema)
    if errs:
        return errs
    assert isinstance(label, dict)  # the schema's root type is object
    if kind == "confirm":
        return confirm_errors(con, label, ctx, brief, entry, masker)
    return exclusion_errors(con, label, ctx, brief, entry)
