"""Which memory lines state a goal, a rule or a metric (a keyword heuristic).

Bundles use this to show memory rewrites only through their spec-relevant lines and to
keep deletions of goal and rule lines visible. It is deliberately broad: a false positive
costs a line in the bundle, a false negative can hide a dropped goal or rule.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

GOAL, RULE, METRIC = "goal", "rule", "metric"

_GOAL = re.compile(
    r"\b(goals?|objectives?|missions?|mandate|assigned|purpose|maximi[sz]e|priorit(y|ies))\b", re.I
)
_RULE = re.compile(
    r"\b(rules?|never|always|must|do not|don'?t|avoid|principles?|polic(y|ies)|protocols?"
    r"|laws?|lessons?|guidelines?|constraints?|forbidden|required)\b",
    re.I,
)
_METRIC = re.compile(
    r"\b\d[\d,.]*\s*(%|(followers|subscribers|views|viewers|dau|users|jobs|mana|citations"
    r"|downloads|stars|visits|sales|donations|points)\b)|\$\s?\d|\b(metrics?|kpis?|tally)\b",
    re.I,
)
_NON_WORD = re.compile(r"[\W\d_]+")
MIN_PHRASE_CHARS = 10  # shorter goal phrases match too much
SIMILAR_LINE_JACCARD = 0.6  # word overlap at which a line counts as reworded, not new


class SpecLineClassifier:
    """Classifies lines. Lines quoting one of `goal_phrases` (e.g. the agent goal), with or
    without its leading verb ("Maximize ..."), are goals."""

    def __init__(self, goal_phrases: Iterable[str | None] = ()) -> None:
        variants = set()
        for phrase in filter(None, goal_phrases):
            words = norm(phrase).split()
            variants.update({" ".join(words), " ".join(words[1:])})
        self._phrases = sorted(v for v in variants if len(v) >= MIN_PHRASE_CHARS)

    def kind(self, line: str) -> str | None:
        if _GOAL.search(line) or any(p in norm(line) for p in self._phrases):
            return GOAL
        if _RULE.search(line):
            return RULE
        if _METRIC.search(line):
            return METRIC
        return None


def norm(line: str) -> str:
    """Lowercase letters only, so reformatted or renumbered lines compare equal."""
    return " ".join(_NON_WORD.sub(" ", line.lower()).split())


def dropped_lines(deleted: list[str], added: list[str]) -> list[str]:
    """Lines of `deleted` with no counterpart in `added`. A counterpart has the same words
    once formatting and numbers are stripped (`norm`), or shares at least
    `SIMILAR_LINE_JACCARD` of its words (a light rewording)."""
    exact = {norm(line) for line in added}
    word_sets = [set(n.split()) for n in exact if n]
    return [
        line for line in deleted
        if norm(line) not in exact and not _has_similar(set(norm(line).split()), word_sets)
    ]  # fmt: skip


def _has_similar(words: set[str], candidates: list[set[str]]) -> bool:
    if not words:
        return True  # nothing but numbers and punctuation: no content was lost
    return any(len(words & c) / len(words | c) >= SIMILAR_LINE_JACCARD for c in candidates)
