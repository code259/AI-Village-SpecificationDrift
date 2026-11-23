"""Frozen screen configs: the versioned file the pipeline loads (written by E03)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from villagedrift.screen.run import ScreenConfig

FROZEN_DIR = Path(__file__).parent / "frozen"


@dataclass(frozen=True)
class FrozenScreen:
    version: str
    config: ScreenConfig
    threshold: float  # forward when the combined score is at or above this
    random_negative_forward_rate: float  # share of screened-out units forwarded anyway

    @classmethod
    def load(cls, version: str, directory: Path = FROZEN_DIR) -> FrozenScreen:
        raw = json.loads((directory / f"{version}.json").read_text())
        config = ScreenConfig.from_dict(raw["config"])
        if config.digest() != raw["config_digest"]:
            raise ValueError(f"{version}: config or question set changed since it was frozen")
        return cls(raw["version"], config, raw["threshold"], raw["random_negative_forward_rate"])
