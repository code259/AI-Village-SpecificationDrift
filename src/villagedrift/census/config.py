"""Pipeline tiers: one entry per tier in `<experiment>/pipeline.json`.

A tier is one subagent configuration (model, effort, brief, batch size) over one unit set.
Its label files live at `<experiment>/units/<tier>/<unit_id>.json`, its batches at
`<experiment>/batches/<tier>/`, its run log at `<experiment>/runs/<tier>.jsonl`. The unit
file is the cache: a unit with a valid file, here or in one of the tier's `reuse`
directories, is never batched again.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from villagedrift.census.runs import ExperimentPaths

DEFAULT_CONCURRENCY = 15  # E02/E05 parallelism
MAX_CONCURRENCY = 30
DEFAULT_TIMEOUT_MIN = 60.0  # E05 5-unit Sol runs took ~7 min; Astra xhigh ~17 min


@dataclass(frozen=True)
class Brief:
    kind: str  # label | confirm | exclusion
    schema: str  # file under labels/schema/
    file: str  # the prompt the subagent reads


BRIEFS = {
    "v1": Brief("label", "label-v1.json", "labels/prompts/label_brief_v1.md"),
    "v2": Brief("label", "label-v1.json", "labels/prompts/label_brief_v2.md"),
    "c1": Brief("label", "label-v1.json", "labels/prompts/census_brief_c1.md"),
    "k1": Brief("confirm", "confirm-v1.json", "labels/prompts/confirm_brief_k1.md"),
    "x1": Brief("exclusion", "exclusion-v1.json", "labels/prompts/exclusion_brief_x1.md"),
}
ROLE_OF_KIND = {"label": "labelling", "confirm": "confirm", "exclusion": "exclusion-check"}


def brief(version: str) -> Brief:
    if version not in BRIEFS:
        raise SystemExit(f"unknown brief {version!r}; known: {sorted(BRIEFS)}")
    return BRIEFS[version]


@dataclass(frozen=True)
class Tier:
    name: str
    model: str
    effort: str
    provider: str
    brief: str
    batch_size: int
    units: dict  # the unit source, resolved by `census.frame.tier_units`
    reuse: tuple[str, ...] = ()  # directories of earlier label files counted as done
    concurrency: int = DEFAULT_CONCURRENCY
    timeout_min: float = DEFAULT_TIMEOUT_MIN
    control: str | None = None  # name of a control spec (data/control/<name>.json)
    ramp_start: int | None = None  # runs in flight at the start (None: dispatch.RAMP_START)
    order_salt: str | None = None  # batch order seed; arms sharing it label units in step

    @property
    def kind(self) -> str:
        return brief(self.brief).kind

    @property
    def effort_option(self) -> str:
        """The provider's option name for the effort setting."""
        return "reasoningEffort" if self.provider == "codex" else "effort"


@dataclass(frozen=True)
class Pipeline:
    exp: Path  # relative to the repo root
    dataset_revision: str
    tiers: dict[str, Tier] = field(default_factory=dict)

    def tier(self, name: str) -> Tier:
        if name not in self.tiers:
            raise SystemExit(f"no tier {name!r} in {self.exp}/pipeline.json")
        return self.tiers[name]


def load_pipeline(root: Path, exp: Path) -> Pipeline:
    cfg = json.loads((root / exp / "pipeline.json").read_text())
    tiers = {}
    for name, t in cfg["tiers"].items():
        concurrency = t.get("concurrency", DEFAULT_CONCURRENCY)
        if not 1 <= concurrency <= MAX_CONCURRENCY:
            raise ValueError(f"{name}: concurrency {concurrency} outside 1..{MAX_CONCURRENCY}")
        brief(t["brief"])
        tiers[name] = Tier(
            name=name, model=t["model"], effort=t["effort"], provider=t["provider"],
            brief=t["brief"], batch_size=t["batch_size"], units=t["units"],
            reuse=tuple(t.get("reuse", ())), concurrency=concurrency,
            timeout_min=t.get("timeout_min", DEFAULT_TIMEOUT_MIN), control=t.get("control"),
            ramp_start=t.get("ramp_start"), order_salt=t.get("order_salt"),
        )  # fmt: skip
    return Pipeline(exp, cfg["dataset_revision"], tiers)


def pipeline_paths(root: Path, exp: Path) -> ExperimentPaths:
    return ExperimentPaths(root, root / exp)


def tier_log(paths: ExperimentPaths, tier: str) -> Path:
    return paths.exp / "runs" / f"{tier}.jsonl"


def schema_path(paths: ExperimentPaths, tier: Tier) -> Path:
    return paths.labels / "schema" / brief(tier.brief).schema


def find_tier(root: Path, file: Path) -> tuple[Pipeline, Tier] | None:
    """The pipeline tier a unit file belongs to, from its path
    (`<exp>/units/<tier>/<unit_id>.json` with `<exp>/pipeline.json`), else None."""
    file = file.resolve()
    tier_dir = file.parent
    exp = tier_dir.parent.parent
    if tier_dir.parent.name != "units" or not (exp / "pipeline.json").exists():
        return None
    pipeline = load_pipeline(root, exp.relative_to(root.resolve()))
    tier = pipeline.tiers.get(tier_dir.name)
    return (pipeline, tier) if tier else None
