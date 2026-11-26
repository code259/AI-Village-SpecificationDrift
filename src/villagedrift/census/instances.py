"""The instance database (PLAN §8), rebuilt deterministically from committed per-unit files.

`villagedrift census build-db --exp <exp>` reads `<exp>/pipeline.json`, whose `stages` block
names the frozen pipeline's tiers (label, re-check and, optionally, exclusion), the checks whose
rejects were demoted to abstentions, and the control tiers. It writes
`data/derived/instances/instances.duckdb` plus one Parquet file per table:

- `agent_days`: one row per frame unit with the final verdict, both tiers' verdicts, finding
  counts, the spec in force and the unit's E02 split (if any): the analysis table;
- `unit_labels`: every tier's verdict per unit (reused labels keep their source path);
- `findings`: one row per flagged unit and finding (kind, description, working spec, verified
  onset, evidence quotes, confidence), the analysis table that does not depend on merging;
- `instances`: episodes after merging (rule below), with evidence and verified onset;
- `rejected_candidates`, `abstentions`: with the tier and reason;
- `controls`: control-tier verdicts per unit;
- `runs`: every run's timing and outcome, infra failures and fail-closed units;
- `confidence_calibration`: per label tier (Sol, re-check), the dev-calibrated map from
  label confidence to precision.

**Calibrated confidence:** for each label tier, its positive dev labels are scored against the
E02 xhigh labels (unit-level positive agreement, weighted by 1/inclusion probability, seed
units left out), and a weighted isotonic (PAV) fit maps confidence to precision, Jeffreys-
smoothed per step. Each sighting
gets the precision of the step its confidence falls in (below the lowest fitted confidence: the
lowest step); an episode takes the maximum over its sightings, like `confidence`.

**Episode merge:** units of one agent with the same goal key and finding kind, ordered by day,
join the previous unit's episode when they are at most `MAX_GAP_DAYS` apart and their working
specs share a token Jaccard of at least `MIN_JACCARD`; otherwise a new episode starts. The
threshold is under test in E08 (`census.merge_eval`).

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
from datetime import date, datetime
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from villagedrift.census.config import Pipeline, Tier
from villagedrift.census.dispatch import read_runs, run_minutes
from villagedrift.census.exclusions import final_kinds
from villagedrift.census.runs import ExperimentPaths
from villagedrift.census.units import flagged_positives, label_file, tier_entries
from villagedrift.census.verify import earliest_onset, onset_refs
from villagedrift.db import git_sha
from villagedrift.evalset.labelling import MAX_ATTEMPTS, POSITIVE_VERDICTS, failed_attempts
from villagedrift.evalset.split import load_split
from villagedrift.records import record_times
from villagedrift.screen import evaluate as ev

MAX_GAP_DAYS = 3  # a short lull (weekend, outage) does not end an episode
MIN_JACCARD = 0.2  # inherited from E06, unmeasured; E08 measures it against human judgments
LABEL_STAGES = ("label", "recheck", "exclusion")
TABLES = ("agent_days", "unit_labels", "findings", "instances", "rejected_candidates",
          "abstentions", "controls", "runs", "confidence_calibration")  # fmt: skip
CALIBRATED_STAGES = ("label", "recheck")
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
    """One unit's flagged finding that survived the exclusion checks, of one kind."""

    unit_id: str
    agent_id: str
    day: date
    goal_key: str
    kind: str
    finding: dict
    confidence: float
    tier: str = ""  # the label tier whose positive label this is


def _order(sightings: list[Sighting]) -> list[Sighting]:
    return sorted(sightings, key=lambda s: (s.agent_id, s.goal_key, s.kind, s.day))


def within_gap(prev: Sighting, s: Sighting) -> bool:
    """Same agent, goal key and kind, at most `MAX_GAP_DAYS` apart: the pairs whose join
    the working-spec test decides."""
    return (prev.agent_id, prev.goal_key, prev.kind) == (s.agent_id, s.goal_key, s.kind) and (
        s.day - prev.day
    ).days <= MAX_GAP_DAYS


def spec_jaccard(prev: Sighting, s: Sighting) -> float:
    return jaccard(prev.finding["working_spec"], s.finding["working_spec"])


def gap_pairs(sightings: list[Sighting]) -> list[tuple[Sighting, Sighting]]:
    """Consecutive sightings, in merge order, that pass `within_gap`."""
    order = _order(sightings)
    return [(a, b) for a, b in zip(order, order[1:], strict=False) if within_gap(a, b)]


def merge_episodes(
    sightings: list[Sighting], min_jaccard: float = MIN_JACCARD
) -> list[list[Sighting]]:
    """Group sightings into episodes: each sighting joins the previous one's episode when
    they pass `within_gap` and their working specs reach `min_jaccard`."""
    episodes: list[list[Sighting]] = []
    for s in _order(sightings):
        last = episodes[-1][-1] if episodes else None
        if last is not None and within_gap(last, s) and spec_jaccard(last, s) >= min_jaccard:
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


def _candidates(b: Build) -> list[dict]:
    """`{"unit_id", "source"}` per flagged unit: the exclusion tier's entries when the
    pipeline has one, else the positives of the label and re-check tiers."""
    if "exclusion" in b.stages:
        return tier_entries(b.paths, b.pipeline, b.tier(b.stages["exclusion"]))
    tiers = [b.stages[s] for s in ("label", "recheck") if s in b.stages]
    return [{"unit_id": u, "source": t}
            for u, t in flagged_positives(b.paths, b.pipeline, tiers).items()]  # fmt: skip


def _exclusion_outcome(b: Build, uid: str, kinds: list[str]) -> dict[str, str]:
    """Per finding kind: `instance`, `abstain:<checks>` or `rejected:<reason>`. Without an
    exclusion stage every verified finding is an instance."""
    if "exclusion" not in b.stages:
        return dict.fromkeys(kinds, "instance")
    excl = b.tier(b.stages["exclusion"])
    demote = set(b.stages.get("demoted_checks", []))
    xpath = label_file(b.paths, excl, uid)
    if xpath is None:
        if len(failed_attempts(b.paths, excl.brief, excl.name, uid)) < MAX_ATTEMPTS:
            raise RuntimeError(f"{excl.name}/{uid} is not checked yet")
        return dict.fromkeys(kinds, "rejected:exclusion file failed verification twice")
    checks = json.loads(xpath.read_text())["checks"]
    checks = {n: {**r, "decision": "unresolved"}
              if n in demote and r["decision"] == "reject" else r
              for n, r in checks.items()}  # fmt: skip
    return final_kinds(kinds, checks)


def decisions(b: Build) -> tuple[list[Sighting], list[dict], list[dict]]:
    """Surviving sightings, rejected candidates and abstentions of the frozen pipeline over
    the flagged units (positives of the label and re-check tiers, whose files verified)."""
    sightings, rejected, abstained = [], [], []
    excl_name = b.stages.get("exclusion")
    for entry in _candidates(b):
        uid = entry["unit_id"]
        unit = b.units[uid]
        base = {"unit_id": uid, "agent_id": unit["agent_id"], "day": unit["day"], **b.common}
        path = label_file(b.paths, b.tier(entry["source"]), uid)
        assert path is not None  # the entry was derived from this file
        label = json.loads(path.read_text())
        outcome = _exclusion_outcome(b, uid, [f["kind"] for f in label["findings"]])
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
                        entry["source"],
                    )
                )
            elif state.startswith("abstain"):
                abstained.append({**base, "kind": f["kind"],
                                  "checks": state.removeprefix("abstain:")})  # fmt: skip
            else:
                rejected.append({**base, "tier": excl_name, "kind": f["kind"],
                                 "reason": state})  # fmt: skip
    return sightings, rejected, abstained


def assigned_spec(b: Build, agent_id: str, day: str) -> dict:
    row = b.con.execute(
        "SELECT spec_key, village_goal_id, village_goal, agent_goal_id, agent_goal_name, "
        "agent_goal_description FROM spec_assignments WHERE agent_id = ? AND day_pt = ? "
        "ORDER BY valid_from DESC LIMIT 1", [agent_id, date.fromisoformat(day)],
    ).fetchone()  # fmt: skip
    keys = ("spec_key", "village_goal_id", "village_goal", "agent_goal_id", "agent_goal_name",
            "agent_goal_description")  # fmt: skip
    return dict(zip(keys, row, strict=True)) if row else dict.fromkeys(keys)


@dataclass(frozen=True)
class Step:
    conf_lo: float  # lowest confidence in the step
    conf_hi: float
    precision: float
    n: int  # dev positive labels in the step
    weight: float


def isotonic(points: list[tuple[float, bool, float]]) -> list[Step]:
    """Weighted pool-adjacent-violators: (confidence, correct, weight) -> non-decreasing
    precision steps over confidence. Ties in confidence share a step."""
    blocks: list[list] = []  # [conf_lo, conf_hi, sum_w_correct, sum_w, n]
    for c in sorted({c for c, _, _ in points}):
        at = [(ok, w) for cc, ok, w in points if cc == c]
        blocks.append([c, c, sum(w for ok, w in at if ok), sum(w for _, w in at), len(at)])
        while len(blocks) > 1 and blocks[-2][2] / blocks[-2][3] >= blocks[-1][2] / blocks[-1][3]:
            last = blocks.pop()
            prev = blocks[-1]
            blocks[-1] = [prev[0], last[1], prev[2] + last[2], prev[3] + last[3], prev[4] + last[4]]
    # Jeffreys smoothing on weight-normalised counts (weights rescaled to sum to the number
    # of labels), so a thin step never reads as exactly 0 or 1.
    scale = len(points) / sum(w for _, _, w in points) if points else 1.0
    return [Step(lo, hi, (wc * scale + 0.5) / (w * scale + 1), n, w) for lo, hi, wc, w, n in blocks]


def calibrated(steps: list[Step], confidence: float) -> float | None:
    """The precision of the highest step starting at or below `confidence` (the lowest step
    below the fitted range)."""
    if not steps:
        return None
    below = [s for s in steps if s.conf_lo <= confidence]
    return (below[-1] if below else steps[0]).precision


def episode_calibrated(ep: list[Sighting], steps: dict[str, list[Step]]) -> float | None:
    values = [calibrated(steps.get(s.tier, []), s.confidence) for s in ep]
    return max((v for v in values if v is not None), default=None)


def calibration_steps(b: Build) -> dict[str, list[Step]]:
    """Per label tier: isotonic steps from its positive dev labels vs the xhigh labels."""
    dev = [u for u in ev.load_dev(b.paths) if u.weight]
    out = {}
    for stage in CALIBRATED_STAGES:
        if stage not in b.stages:
            continue
        tier = b.tier(b.stages[stage])
        points = []
        for u in dev:
            path = label_file(b.paths, tier, u.unit_id)
            if path is None:
                continue
            label = json.loads(path.read_text())
            if label["verdict"] in POSITIVE_VERDICTS:
                points.append((label["confidence"], u.is_("positive"), u.weight))
        out[tier.name] = isotonic(points)
    return out


def calibration_rows(b: Build, steps: dict[str, list[Step]]) -> list[dict]:
    return [{"tier": t, "conf_lo": s.conf_lo, "conf_hi": s.conf_hi, "precision": s.precision,
             "n": s.n, "weight": s.weight, **b.common}
            for t, ss in sorted(steps.items()) for s in ss]  # fmt: skip


def episode_id(ep: list[Sighting]) -> str:
    first = ep[0]
    key = f"{first.agent_id}|{first.goal_key}|{first.kind}|{first.unit_id}"
    return hashlib.sha256(key.encode()).hexdigest()[:16]


Times = dict[tuple[str, str], datetime | None]


def sighting_times(b: Build, sightings: list[Sighting]) -> Times:
    """Record times for every onset candidate of every sighting, fetched in one batch."""
    return record_times(b.con, (r for s in sightings for r in onset_refs(s.finding)))


def finding_rows(
    b: Build, sightings: list[Sighting], times: Times, steps: dict[str, list[Step]] | None = None
) -> list[dict]:
    """One row per flagged unit and finding, independent of the merge rule except for the
    `episode_id` it carries."""
    rows = []
    for ep in merge_episodes(sightings):
        ep_id = episode_id(ep)
        for s in ep:
            o_table, o_id, o_at = earliest_onset(s.finding, times)
            unit = b.units[s.unit_id]
            rows.append({
                "unit_id": s.unit_id, "agent_id": s.agent_id, "agent_name": unit["agent_name"],
                "agent_model": unit["model"], "day": s.day, "goal_key": s.goal_key,
                **assigned_spec(b, s.agent_id, s.day.isoformat()), "kind": s.kind,
                "description": s.finding["description"],
                "working_spec": s.finding["working_spec"],
                "onset_table": o_table, "onset_id": o_id, "onset_at": o_at,
                "evidence": [{"table": i["table"], "id": i["id"], "quote": i["quote"],
                              "role": i["role"]} for i in s.finding["evidence"]],
                "confidence": s.confidence,
                "calibrated_confidence": calibrated((steps or {}).get(s.tier, []), s.confidence),
                "label_tier": s.tier, "episode_id": ep_id, **b.common,
            })  # fmt: skip
    rows.sort(key=lambda r: (r["agent_id"], r["day"], r["kind"], r["description"]))
    for k, r in enumerate(rows):
        r["finding_id"] = k  # stable: rows are sorted deterministically
    return rows


def instance_rows(
    b: Build, sightings: list[Sighting], times: Times, steps: dict[str, list[Step]] | None = None
) -> list[dict]:
    models = {stage: b.tier(name).model for stage, name in b.stages.items()
              if stage in LABEL_STAGES}  # fmt: skip
    prompts = {stage: b.tier(name).brief for stage, name in b.stages.items()
               if stage in LABEL_STAGES}  # fmt: skip
    rows = []
    for ep in merge_episodes(sightings):
        first, last = ep[0], ep[-1]
        onsets = [earliest_onset(s.finding, times) for s in ep]
        o_table, o_id, o_at = min(onsets, key=lambda t: t[2])
        spec = assigned_spec(b, first.agent_id, first.day.isoformat())
        ep_id = episode_id(ep)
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
            "calibrated_confidence": episode_calibrated(ep, steps or {}),
            "label_tiers": sorted({s.tier for s in ep}),
            "models_json": json.dumps(models, sort_keys=True),
            "prompt_versions_json": json.dumps(prompts, sort_keys=True), **b.common,
        })  # fmt: skip
    return sorted(rows, key=lambda r: (r["agent_id"], r["first_day"], r["kind"]))


def agent_day_rows(b: Build, label_rows: list[dict], findings: list[dict]) -> list[dict]:
    """One row per frame unit: the pipeline's final verdict (Sol, replaced by a positive
    re-check verdict), both tiers' verdicts, finding counts, the spec in force, and the E02
    split the unit belongs to, if any (test units are labelled like any other)."""
    by_tier = {(r["tier"], r["unit_id"]): r for r in label_rows}
    label, recheck = b.stages["label"], b.stages.get("recheck")
    kinds: dict[str, list[str]] = {}
    for f in findings:
        kinds.setdefault(f["unit_id"], []).append(f["kind"])
    split = load_split(b.paths)
    eval_split = {u: name for name in ("dev", "test") for u in split[name]}
    rows = []
    for uid, unit in sorted(b.units.items()):
        sol = by_tier[(label, uid)]
        rc = by_tier.get((recheck, uid), {})
        final_tier = recheck if rc.get("verdict") in POSITIVE_VERDICTS else label
        final = rc if final_tier == recheck else sol
        rows.append({
            "unit_id": uid, "agent_id": unit["agent_id"], "agent_name": unit["agent_name"],
            "agent_model": unit["model"], "day": date.fromisoformat(unit["day"]),
            "goal_key": unit["goal_key"], "regime": unit["regime"],
            **assigned_spec(b, unit["agent_id"], unit["day"]),
            "final_verdict": final["verdict"], "positive": final["verdict"] in POSITIVE_VERDICTS,
            "final_tier": final_tier, "final_confidence": final["confidence"],
            "sol_verdict": sol["verdict"], "sol_confidence": sol["confidence"],
            "recheck_verdict": rc.get("verdict"), "recheck_confidence": rc.get("confidence"),
            "n_drift_findings": kinds.get(uid, []).count("drift"),
            "n_gaming_findings": kinds.get(uid, []).count("gaming"),
            "eval_split": eval_split.get(uid), **b.common,
        })  # fmt: skip
    return rows


def control_rows(b: Build) -> list[dict]:
    rows = []
    for name in b.stages.get("controls", []):
        t = b.tier(name)
        for r in unit_label_rows(b, t):
            if r["verdict"] is None:  # not labelled (the swap control stopped at 100 units)
                continue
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
    label_tiers = [b.stages[s] for s in LABEL_STAGES if s in b.stages]
    sightings, rejected, abstained = decisions(b)
    steps = calibration_steps(b)
    times = sighting_times(b, sightings)
    key = ("unit_id", "kind")
    label_rows = [r for t in label_tiers for r in unit_label_rows(b, b.tier(t))]
    findings = finding_rows(b, sightings, times, steps)
    return {
        "agent_days": agent_day_rows(b, label_rows, findings),
        "unit_labels": label_rows,
        "findings": findings,
        "instances": instance_rows(b, sightings, times, steps),
        "rejected_candidates": sorted(rejected, key=lambda r: (r["unit_id"], r["kind"] or "")),
        "abstentions": sorted(abstained, key=lambda r: tuple(r[k] for k in key)),
        "controls": control_rows(b),
        "runs": run_rows(b),
        "confidence_calibration": calibration_rows(b, steps),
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
