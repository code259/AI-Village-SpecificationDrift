"""Units a tier works on: the frame, dev, samples, and sets derived from earlier tiers.

A derived set (re-check, confirm candidates, flagged positives) is materialised once to
`<experiment>/candidates/<tier>.json`, after its upstream tiers are complete, and read from
there afterwards, so a tier's unit set never shifts under a running census.
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path

import pyarrow.parquet as pq

from villagedrift.census.config import Pipeline, Tier
from villagedrift.census.runs import ExperimentPaths
from villagedrift.evalset.labelling import POSITIVE_VERDICTS
from villagedrift.evalset.split import load_split
from villagedrift.evalset.store import write_json

INDIVIDUAL_ERA_START = date(2026, 7, 6)  # PLAN §3: individual goals from this day


def frame_units(paths: ExperimentPaths) -> dict[str, dict]:
    """Every agent-day of the frame (`labels/frame.csv`), with agent name and model."""
    agents = {
        r["id"]: r
        for r in pq.read_table(paths.derived / "agents.parquet").to_pylist()
    }  # fmt: skip
    with paths.frame_csv.open() as f:
        rows = list(csv.DictReader(f))
    out = {}
    for r in rows:
        a = agents.get(r["agent_id"], {})
        out[r["unit_id"]] = {**r, "agent_name": a.get("name", ""),
                             "model": a.get("model_string", "")}  # fmt: skip
    return out


def hash_order(salt: str, ids: list[str]) -> list[str]:
    return sorted(ids, key=lambda uid: hashlib.sha256(f"{salt}:{uid}".encode()).hexdigest())


def label_file(paths: ExperimentPaths, tier: Tier, uid: str) -> Path | None:
    """The unit's label file in the tier's own directory, else in a reuse directory."""
    own = paths.label_dir(tier.brief, tier.name) / f"{uid}.json"
    if own.exists():
        return own
    for d in tier.reuse:
        p = paths.root / d / f"{uid}.json"
        if p.exists():
            return p
    return None


def read_label(paths: ExperimentPaths, tier: Tier, uid: str) -> dict | None:
    p = label_file(paths, tier, uid)
    return json.loads(p.read_text()) if p else None


def is_positive(label: dict | None) -> bool:
    return bool(label) and label["verdict"] in POSITIVE_VERDICTS


def candidates_file(paths: ExperimentPaths, tier: str) -> Path:
    return paths.exp / "candidates" / f"{tier}.json"


def eval_ids(paths: ExperimentPaths) -> set[str]:
    """The 499 eval-set units (dev and test ids; no labels are read)."""
    split = load_split(paths)
    return set(split["dev"]) | set(split["test"])


def base_set(paths: ExperimentPaths, spec: dict) -> list[str]:
    """`{"set": "dev" | "frame", "sample": {"salt", "n", "era"?, "exclude"?}}` (sample
    optional; `"exclude": "eval"` drops the eval-set units before sampling)."""
    if spec["set"] == "dev":
        ids = sorted(load_split(paths)["dev"])
    elif spec["set"] == "frame":
        ids = sorted(frame_units(paths))
    else:
        raise ValueError(f"unknown unit set {spec['set']!r}")
    sample = spec.get("sample")
    if not sample:
        return ids
    if sample.get("era") == "individual":
        ids = [u for u in ids if date.fromisoformat(u.split("_")[1]) >= INDIVIDUAL_ERA_START]
    if sample.get("exclude") == "eval":
        ids = sorted(set(ids) - eval_ids(paths))
    elif "exclude" in sample:
        raise ValueError(f"unknown exclusion {sample['exclude']!r}")
    return sorted(hash_order(sample["salt"], ids)[: sample["n"]])


def hypothesis(tier: str, label: dict) -> dict:
    """What a confirm subagent sees of an earlier label: no record ids, no quotes."""
    return {
        "tier": tier,
        "verdict": label["verdict"],
        "summary": label["summary"],
        "findings": [
            {"kind": f["kind"], "description": f["description"], "working_spec": f["working_spec"]}
            for f in label["findings"]
        ],
    }


Triggers = Callable[[str, dict], list[dict]]  # (unit_id, positive label) -> triggered checks


def flagged_positives(
    paths: ExperimentPaths, pipeline: Pipeline, tiers: Sequence[str]
) -> dict[str, str]:
    """Unit -> the tier whose positive label it carries, over `tiers` (later tiers win)."""
    source: dict[str, str] = {}
    for name in tiers:
        src = pipeline.tier(name)
        for uid in tier_unit_ids(paths, pipeline, src):
            if is_positive(read_label(paths, src, uid)):
                source[uid] = name
    return dict(sorted(source.items()))


def final_split(
    paths: ExperimentPaths, pipeline: Pipeline, universe: str, positives_of: Sequence[str]
) -> tuple[list[str], list[str]]:
    """The pipeline's final positives and negatives over the units of `universe` (its label
    tier): positive if any of `positives_of` labelled it positive. Units without a verified
    label in `universe` (fail-closed) are in neither list."""
    pos = flagged_positives(paths, pipeline, positives_of)
    src = pipeline.tier(universe)
    labelled = [u for u in tier_unit_ids(paths, pipeline, src) if label_file(paths, src, u)]
    return sorted(u for u in labelled if u in pos), sorted(u for u in labelled if u not in pos)


def derive_units(
    paths: ExperimentPaths, pipeline: Pipeline, tier: Tier, triggers: Triggers | None
) -> list[dict]:
    """Entries `{"unit_id", ...extras}` of a derived unit set, from upstream label files."""
    spec = tier.units
    if "recheck" in spec:
        r = spec["recheck"]
        src = pipeline.tier(r["source"])
        out = []
        for uid in sorted(tier_unit_ids(paths, pipeline, src)):
            label = read_label(paths, src, uid)
            if label and not is_positive(label) and label["confidence"] <= r["cutoff"]:
                out.append({"unit_id": uid})
        return out
    if "candidates" in spec:
        c = spec["candidates"]
        hyp: dict[str, dict] = {}
        for name in c["positives_of"]:
            src = pipeline.tier(name)
            for uid in tier_unit_ids(paths, pipeline, src):
                label = read_label(paths, src, uid)
                if is_positive(label):
                    hyp[uid] = hypothesis(name, label)  # later tiers take precedence
        out = [{"unit_id": uid, "hypothesis": h, "sampled_negative": False}
               for uid, h in sorted(hyp.items())]  # fmt: skip
        neg = c.get("negatives")
        if neg:
            src = pipeline.tier(neg["of"])
            pool = [u for u in tier_unit_ids(paths, pipeline, src) if u not in hyp]
            for uid in sorted(hash_order(neg["salt"], pool)[: neg["n"]]):
                label = read_label(paths, src, uid)
                assert label is not None  # upstream is complete
                out.append({"unit_id": uid, "hypothesis": hypothesis(neg["of"], label),
                            "sampled_negative": True})  # fmt: skip
        return sorted(out, key=lambda e: e["unit_id"])
    if "flagged" in spec:
        if triggers is None:
            raise ValueError("flagged units need the exclusion triggers")
        out = []
        for uid, name in flagged_positives(
            paths, pipeline, spec["flagged"]["positives_of"]
        ).items():
            label = read_label(paths, pipeline.tier(name), uid)
            assert label is not None
            kinds = [f["kind"] for f in label["findings"]]
            out.append({"unit_id": uid, "source": name, "kinds": kinds,
                        "checks": triggers(uid, label)})  # fmt: skip
        return out
    if "review" in spec:
        # A blind review: entries carry no earlier verdict (`sampled_negative` is
        # bookkeeping, stripped from batch files).
        r = spec["review"]
        pos, neg = final_split(paths, pipeline, r["of"], r["positives_of"])
        n = r["negatives"]
        sampled = hash_order(n["salt"], neg)[: n["n"]]
        out = [{"unit_id": u, "sampled_negative": False} for u in pos]
        out += [{"unit_id": u, "sampled_negative": True} for u in sampled]
        return sorted(out, key=lambda e: e["unit_id"])
    raise ValueError(f"{tier.name}: unknown unit source {spec}")


def is_derived(tier: Tier) -> bool:
    return "set" not in tier.units


def tier_entries(
    paths: ExperimentPaths, pipeline: Pipeline, tier: Tier,
    triggers: Triggers | None = None, upstream_complete: Callable[[Tier], bool] | None = None,
) -> list[dict]:  # fmt: skip
    """A tier's unit entries. Derived sets are materialised on first use, which needs the
    upstream tiers complete (checked with `upstream_complete`)."""
    if not is_derived(tier):
        return [{"unit_id": uid} for uid in base_set(paths, tier.units)]
    path = candidates_file(paths, tier.name)
    if path.exists():
        return json.loads(path.read_text())["units"]
    if upstream_complete is None:
        raise SystemExit(f"{tier.name}: unit set not materialised yet (run `census next`)")
    for name in upstream_tiers(tier):
        if not upstream_complete(pipeline.tier(name)):
            raise SystemExit(f"{tier.name}: upstream tier {name} is not complete")
    entries = derive_units(paths, pipeline, tier, triggers)
    write_json(path, {"tier": tier.name, "source": tier.units, "units": entries})
    return entries


def tier_unit_ids(paths: ExperimentPaths, pipeline: Pipeline, tier: Tier) -> list[str]:
    return [e["unit_id"] for e in tier_entries(paths, pipeline, tier)]


def upstream_tiers(tier: Tier) -> list[str]:
    spec = tier.units
    if "recheck" in spec:
        return [spec["recheck"]["source"]]
    if "candidates" in spec:
        c = spec["candidates"]
        return [*c["positives_of"], *([c["negatives"]["of"]] if c.get("negatives") else [])]
    if "flagged" in spec:
        return list(spec["flagged"]["positives_of"])
    if "review" in spec:
        r = spec["review"]
        return list(dict.fromkeys([r["of"], *r["positives_of"]]))
    return []
