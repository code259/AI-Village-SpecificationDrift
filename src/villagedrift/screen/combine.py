"""From answers to one score per unit.

A question set names, for each question, which outcomes point to a positive unit; the
signal is the probability of those outcomes. Parts of a split day combine by max per
question (a divergence seen in either half counts). Questions then combine by a rule.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

QUESTION_DIR = Path(__file__).parent / "questions"
RULES = ("max", "mean", "noisy_or")


@dataclass(frozen=True)
class QuestionSet:
    version: str
    questions: dict[str, dict]  # name -> request body (type, instructions, criteria)
    signals: dict[str, dict]  # name -> {"positive": [...], "kind": "drift" | "gaming"}

    @classmethod
    def load(cls, version: str, directory: Path = QUESTION_DIR) -> QuestionSet:
        raw = json.loads((directory / f"{version}.json").read_text())
        qs = cls(raw["version"], raw["questions"], raw["signals"])
        if qs.version != version or set(qs.questions) != set(qs.signals):
            raise ValueError(f"question set {version}: version or signal names do not match")
        return qs


def signal(answer: dict, positive: list[str]) -> float:
    """Probability of the positive outcomes. NaN for a refusal."""
    kind = answer["type"]
    if kind == "noul":
        p = float(answer["noul"])
        return sum(p if o == "true" else 1 - p for o in positive)
    if kind in ("choice", "score"):
        return sum(float(answer["probabilities"][o]) for o in positive)
    if kind == "refusal":
        return math.nan
    raise ValueError(f"unknown answer type {kind!r}")


def max_over_parts(parts: list[dict[str, float]]) -> dict[str, float]:
    """Per question, the highest signal over the parts of a split day."""
    return {q: max(p[q] for p in parts) for q in parts[0]}


def combine(signals: dict[str, float], rule: str, names: list[str]) -> float:
    """One unit score from the named question signals. A name `a|b` stands for the max of
    signals a and b. A refusal (NaN) scores 1, so the unit is forwarded: the screen errs
    toward recall."""
    values = [max(signals[p] for p in n.split("|")) for n in names]
    if any(math.isnan(v) for v in values):
        return 1.0
    if rule == "max":
        return max(values)
    if rule == "mean":
        return sum(values) / len(values)
    if rule == "noisy_or":
        return 1 - math.prod(1 - v for v in values)
    raise ValueError(f"unknown rule {rule!r}; one of {RULES}")
