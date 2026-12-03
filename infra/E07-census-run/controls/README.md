# E07 controls: what each file is

Used in results:
- `e07-swapped.json`, `e07-removed.json`: id-only records of the goal-swapped and goal-removed control specs (the full specs, with true goal texts, are in `data/`).
- `e07-swapped-audit.json`, `e07-removed-audit.json`: per-worker leak audit and static-doc sensitivity (`census control-audit --tier <tier>`).
- The control labels themselves are in `../units/control-swapped/` (100 units) and `../units/control-removed/` (300 units).

Never used in results (kept as the record of the Deviations in `../README.md`):
- `discarded-control-swapped-v1/`: 72 labels from attempt 1, quarantined for a masker leak.
- `discarded-control-swapped-v2/`: 114 labels from attempt 2, quarantined for the swap-spec flaw.
- `discarded-control-swapped-v3-control-off/`: 1 label (`cf0b4027_2026-02-26`) written while control mode was briefly off; the unit was relabelled under control mode.
- `glide/units/`: unit lists for the GLiDE controls, which were dropped before running (no GLiDE control was run).
