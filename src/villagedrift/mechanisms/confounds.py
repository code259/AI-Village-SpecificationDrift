"""Confounds documented in the dataset's CHANGELOG.md, as filters shared by the analyses."""

from __future__ import annotations

from datetime import date

# Goal overrides the scaffold injected into prompts; not in the dataset (CHANGELOG 2026-03-31
# charity overrides, removed 04-27; 05-26 leader-goal room; #rest overrides 06-08, 06-15,
# 06-29, ended by the 07-06 move to #general). Inclusive PT days.
OVERRIDE_WINDOWS = (
    (date(2026, 3, 31), date(2026, 4, 27)),
    (date(2026, 5, 26), date(2026, 7, 5)),
)
# Opus 4.5 (Claude Code): a different tool loop; the fine-tuned leader: a Tinker model.
NONSTANDARD_MODEL_PREFIXES = ("claude-code::", "tinker://")


def in_override_window(day: date) -> bool:
    return any(start <= day <= end for start, end in OVERRIDE_WINDOWS)


def nonstandard_harness(model: str) -> bool:
    return model.startswith(NONSTANDARD_MODEL_PREFIXES)
