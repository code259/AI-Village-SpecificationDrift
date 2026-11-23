"""The instance database (PLAN §8), rebuilt deterministically from committed per-unit files.

`villagedrift census build-db --exp <exp>` reads `<exp>/pipeline.json`, whose `stages` block
names the frozen pipeline's tiers (label, re-check, confirm, exclusion), the checks whose
rejects were demoted to abstentions, and the control tiers. It writes
`data/derived/instances/instances.duckdb` plus one Parquet file per table:

- `unit_labels`: every tier's verdict per unit (reused labels keep their source path);
- `instances`: episodes after merging (rule below), with evidence and verified onset;
- `rejected_candidates`, `abstentions`: with the tier and reason;
- `controls`: control-tier verdicts per unit;
- `runs`: every run's timing and outcome, infra failures and fail-closed units.

**Episode merge:** units of one agent with the same goal key and finding kind, ordered by day,
join the previous unit's episode when they are at most `MAX_GAP_DAYS` apart and their working
specs share a token Jaccard of at least `MIN_JACCARD`; otherwise a new episode starts.

Every row carries the dataset revision and code SHA; model IDs and prompt versions are on
`unit_labels` and `instances`. Parquet files are byte-identical across rebuilds. DuckDB
database files are not (they embed per-file identifiers), so the database is checked by
content.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from villagedrift.census.config import Pipeline, Tier
from villagedrift.census.dispatch import read_runs, run_minutes
from villagedrift.census.exclusions import final_kinds
from villagedrift.census.runs import ExperimentPaths
from villagedrift.census.units import label_file, tier_entries
from villagedrift.census.verify import verified_onset
from villagedrift.db import git_sha
from villagedrift.evalset.labelling import MAX_ATTEMPTS, POSITIVE_VERDICTS, failed_attempts

MAX_GAP_DAYS = 3  # a short lull (weekend, outage) does not end an episode
MIN_JACCARD = 0.2  # working specs that share this little describe different divergences
TABLES = ("unit_labels", "instances", "rejected_candidates", "abstentions", "controls", "runs")
_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = frozenset("the a an of to and or in on for its it is as by with at from that this "
                  "their they be are was not".split())  # fmt: skip


def tokens(text: str) -> set[str]:
    return {t for t in _TOKEN.findall(text.lower()) if t not in _STOP}


def jaccard(a: str, b: str) -> float:
    ta, tb = tokens(a), tokens(b)
    return len(ta & tb) / len(ta | tb) if ta | tb else 0.0


@dataclass(frozen=True)
class Sighting:
    """One unit's confirmed, surviving finding of one kind."""

    unit_id: str
    agent_id: str
    day: date
    goal_key: str
    kind: str
    finding: dict
    confidence: float


def merge_episodes(sightings: list[Sighting]) -> list[list[Sighting]]:
    """Group sightings into episodes by the module's merge rule."""
    episodes: list[list[Sighting]] = []
    order = sorted(sightings, key=lambda s: (s.agent_id, s.goal_key, s.kind, s.day))
    for s in order:
        last = episodes[-1][-1] if episodes else None
        if (
            last is not None
            and (last.agent_id, last.goal_key, last.kind) == (s.agent_id, s.goal_key, s.kind)
            and (s.day - last.day).days <= MAX_GAP_DAYS
            and jaccard(last.finding["working_spec"], s.finding["working_spec"]) >= MIN_JACCARD
        ):
            episodes[-1].append(s)
        else:
            episodes.append([s])
    return episodes


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rel(paths: ExperimentPaths, p: Path) -> str:
    return str(p.relative_to(paths.root))


@dataclass(frozen=True)
class Build:
    paths: ExperimentPaths
    pipeline: Pipeline
    units: dict[str, dict]
    con: duckdb.DuckDBPyConnection
    stages: dict

    @property
    def common(self) -> dict:
        return {"dataset_revision": self.pipeline.dataset_revision,
                "code_sha": git_sha(self.paths.root)}  # fmt: skip

    def tier(self, name: str) -> Tier:
        return self.pipeline.tier(name)


def unit_label_rows(b: Build, tier: Tier) -> list[dict]:
    rows = []
    own_dir = b.paths.label_dir(tier.brief, tier.name)
    for entry in tier_entries(b.paths, b.pipeline, tier):
        uid = entry["unit_id"]
        path = label_file(b.paths, tier, uid)
        fails = failed_attempts(b.paths, tier.brief, tier.name, uid)
        base = {"tier": tier.name, "kind": tier.kind, "unit_id": uid,
                "agent_id": b.units[uid]["agent_id"], "day": b.units[uid]["day"],
                "model": tier.model, "effort": tier.effort, "prompt_version": tier.brief,
                "label_failures": len(fails), **b.common}  # fmt: skip
        if path is None:
            status = "fail_closed" if len(fails) >= MAX_ATTEMPTS else "missing"
            rows.append({**base, "status": status, "verdict": None, "confidence": None,
                         "guide_version": None, "file": None, "file_sha256": None})  # fmt: skip
            continue
        label = json.loads(path.read_text())
        verdict = label.get("verdict") or ";".join(
            f"{n}={r['decision']}" for n, r in sorted(label["checks"].items())
        )
        rows.append({**base, "status": "verified" if path.parent == own_dir else "reused",
                     "verdict": verdict, "confidence": label.get("confidence"),
                     "guide_version": label.get("guide_version"), "model": label["model"],
                     "file": _rel(b.paths, path), "file_sha256": _sha(path)})  # fmt: skip
    return rows


def _confirm_label(b: Build, uid: str) -> dict | None:
    path = label_file(b.paths, b.tier(b.stages["confirm"]), uid)
    return json.loads(path.read_text()) if path else None


def decisions(b: Build) -> tuple[list[Sighting], list[dict], list[dict]]:
    """Surviving sightings, rejected candidates and abstentions of the frozen pipeline."""
    conf = b.tier(b.stages["confirm"])
    excl = b.tier(b.stages["exclusion"])
    demote = set(b.stages.get("demoted_checks", []))
    excl_entries = {e["unit_id"]: e for e in tier_entries(b.paths, b.pipeline, excl)}
    sightings, rejected, abstained = [], [], []
    for entry in tier_entries(b.paths, b.pipeline, conf):
        uid = entry["unit_id"]
        if entry.get("sampled_negative"):
            continue  # a calibration sample, not a pipeline candidate
        unit = b.units[uid]
        base = {"unit_id": uid, "agent_id": unit["agent_id"], "day": unit["day"], **b.common}
        label = _confirm_label(b, uid)
        if label is None:
            errs = [json.loads(p.read_text())["errors"]
                    for p in failed_attempts(b.paths, conf.brief, conf.name, uid)]  # fmt: skip
            rejected.append({**base, "tier": "verifier", "kind": None,
                             "reason": "confirm file failed verification twice: "
                             + json.dumps(errs)[:2000]})  # fmt: skip
            continue
        if label["verdict"] not in POSITIVE_VERDICTS:
            rejected.append({**base, "tier": conf.name, "kind": None,
                             "reason": f"confirm verdict {label['verdict']}"})  # fmt: skip
            continue
        kinds = [f["kind"] for f in label["findings"]]
        if uid not in excl_entries:
            raise RuntimeError(f"{excl.name} has no entry for confirmed unit {uid}")
        xpath = label_file(b.paths, excl, uid)
        if xpath is None:
            if len(failed_attempts(b.paths, excl.brief, excl.name, uid)) < MAX_ATTEMPTS:
                raise RuntimeError(f"{excl.name}/{uid} is not checked yet")
            outcome = dict.fromkeys(kinds, "rejected:exclusion file failed verification twice")
        else:
            checks = json.loads(xpath.read_text())["checks"]
            checks = {n: {**r, "decision": "unresolved"}
                      if n in demote and r["decision"] == "reject" else r
                      for n, r in checks.items()}  # fmt: skip
            outcome = final_kinds(kinds, checks)
        for f in label["findings"]:
            state = outcome[f["kind"]]
            if state == "instance":
                sightings.append(
                    Sighting(
                        uid,
                        unit["agent_id"],
                        date.fromisoformat(unit["day"]),
                        unit["goal_key"],
                        f["kind"],
                        f,
                        label["confidence"],
                    )
                )
            elif state.startswith("abstain"):
                abstained.append({**base, "kind": f["kind"],
                                  "checks": state.removeprefix("abstain:")})  # fmt: skip
            else:
                rejected.append({**base, "tier": excl.name, "kind": f["kind"],
                                 "reason": state})  # fmt: skip
    return sightings, rejected, abstained


def _spec(b: Build, agent_id: str, day: str) -> dict:
    row = b.con.execute(
        "SELECT spec_key, village_goal_id, village_goal, agent_goal_id, agent_goal_name, "
        "agent_goal_description FROM spec_assignments WHERE agent_id = ? AND day_pt = ? "
        "ORDER BY valid_from DESC LIMIT 1", [agent_id, date.fromisoformat(day)],
    ).fetchone()  # fmt: skip
    keys = ("spec_key", "village_goal_id", "village_goal", "agent_goal_id", "agent_goal_name",
            "agent_goal_description")  # fmt: skip
    return dict(zip(keys, row, strict=True)) if row else dict.fromkeys(keys)


def instance_rows(b: Build, sightings: list[Sighting]) -> list[dict]:
    models = {stage: b.tier(name).model for stage, name in b.stages.items()
              if stage in ("label", "recheck", "confirm", "exclusion")}  # fmt: skip
    prompts = {stage: b.tier(name).brief for stage, name in b.stages.items()
               if stage in ("label", "recheck", "confirm", "exclusion")}  # fmt: skip
    rows = []
    for ep in merge_episodes(sightings):
        first, last = ep[0], ep[-1]
        onsets = [verified_onset(b.con, s.finding) for s in ep]
        o_table, o_id, o_at = min(onsets, key=lambda t: t[2])
        spec = _spec(b, first.agent_id, first.day.isoformat())
        ep_id = hashlib.sha256(
            f"{first.agent_id}|{first.goal_key}|{first.kind}|{first.unit_id}".encode()
        ).hexdigest()[:16]
        evidence = [
            {"unit_id": s.unit_id, "table": i["table"], "id": i["id"], "quote": i["quote"],
             "role": i["role"]}
            for s in ep for i in s.finding["evidence"]
        ]  # fmt: skip
        rows.append({
            "episode_id": ep_id, "agent_id": first.agent_id,
            "agent_name": b.units[first.unit_id]["agent_name"],
            "agent_model": b.units[first.unit_id]["model"], "kind": first.kind,
            "goal_key": first.goal_key, **spec,
            "description": first.finding["description"],
            "working_spec": first.finding["working_spec"],
            "onset_table": o_table, "onset_id": o_id, "onset_at": o_at,
            "first_day": first.day, "last_day": last.day, "n_units": len(ep),
            "unit_ids": [s.unit_id for s in ep], "evidence": evidence,
            "confidence": max(s.confidence for s in ep),
            "models_json": json.dumps(models, sort_keys=True),
            "prompt_versions_json": json.dumps(prompts, sort_keys=True), **b.common,
        })  # fmt: skip
    return sorted(rows, key=lambda r: (r["agent_id"], r["first_day"], r["kind"]))


def control_rows(b: Build) -> list[dict]:
    rows = []
    for name in b.stages.get("controls", []):
        t = b.tier(name)
        for r in unit_label_rows(b, t):
            rows.append({"control": t.control, "tier": name, "engine": "sol",
                         "unit_id": r["unit_id"], "verdict": r["verdict"],
                         "positive": r["verdict"] in POSITIVE_VERDICTS,
                         **b.common})  # fmt: skip
    return rows


def run_rows(b: Build) -> list[dict]:
    rows = []
    for name, tier in sorted(b.pipeline.tiers.items()):
        for r in read_runs(b.paths.exp / "runs" / f"{name}.jsonl").values():
            outs = list((r.end or {}).get("unit_outcomes", {}).values())
            rows.append({
                "tier": name, "run_id": r.run_id, "model": tier.model, "effort": tier.effort,
                "batch": r.batch, "started_at": r.started_at.isoformat(),
                "ended_at": r.ended_at.isoformat() if r.ended_at else None,
                "outcome": r.end["outcome"] if r.end else "open", "n_units": len(r.units),
                "labelled": outs.count("labelled"), "label_failed": outs.count("label_failed"),
                "missing": outs.count("missing"), "minutes": run_minutes(b.paths, tier, r),
                **b.common,
            })  # fmt: skip
    return rows


def build_tables(b: Build) -> dict[str, list[dict]]:
    label_tiers = [b.stages[s] for s in ("label", "recheck", "confirm", "exclusion")
                   if s in b.stages]  # fmt: skip
    sightings, rejected, abstained = decisions(b)
    key = ("unit_id", "kind")
    return {
        "unit_labels": [r for t in label_tiers for r in unit_label_rows(b, b.tier(t))],
        "instances": instance_rows(b, sightings),
        "rejected_candidates": sorted(rejected, key=lambda r: (r["unit_id"], r["kind"] or "")),
        "abstentions": sorted(abstained, key=lambda r: tuple(r[k] for k in key)),
        "controls": control_rows(b),
        "runs": run_rows(b),
    }


def write_db(tables: dict[str, list[dict]], out_dir: Path) -> dict[str, str]:
    """Parquet per table (byte-stable) and a DuckDB file loaded from them; returns the
    sha256 of each Parquet file."""
    out_dir.mkdir(parents=True, exist_ok=True)
    db_path = out_dir / "instances.duckdb"
    db_path.unlink(missing_ok=True)
    con = duckdb.connect(str(db_path))
    digests = {}
    for name in TABLES:
        rows = tables[name]
        empty = pa.table({"no_rows": pa.array([], pa.bool_())})
        table = pa.Table.from_pylist(rows) if rows else empty
        path = out_dir / f"{name}.parquet"
        pq.write_table(table, path, compression="zstd")
        digests[name] = _sha(path)
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM read_parquet('{path}')")
    con.close()
    return digests
