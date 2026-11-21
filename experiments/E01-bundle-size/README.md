# E01: Bundle size and composition

Status: running   ·   Date frozen: 2026-11-21   ·   Data rev: 57595f73   ·   Code: d3992e9 (before), feat/bundle-fixes (after)

## Question
- Do the bundle fixes (recap de-duplication, rewrite-aware memory, standby-loop collapse, token budget) bring trajectory bundles under Jev 1.13's 32k-token window, while keeping the spec, a drift anchor, and goal/rule deletions?

## Setup
- Data: main-village `activity_days`, ordered by `(agent_id, day_pt)`. `random.seed(1)` then `random.sample(rows, 60)`. One trajectory bundle per sampled agent-day (one PT day).
- Method: `measure.py` renders each bundle and records chars per section. Tokens are estimated as chars / 4.
- Runs:
  - `before`: code at d3992e9.
  - `after-nobudget`: the fixes with the token budget off, which shows the structural effect alone.
  - `after`: the fixes with the default `BundleLimits.max_tokens`.
- Metrics: median and p90 tokens, share of bundles over 32k tokens, share of all bundle text per section. For `after`: how many bundles hit the budget, and which sections were cut.
- Decision rule:
  - Keep the fixes if `after-nobudget` lowers the median by ≥ 30% and every bundle keeps its spec section.
  - The budget default is provisional. The Jev pilot picks the final value.

## Positive result → implications
- Would see: median and p90 fall well below 32k without the budget; memory's share drops from about 60%; the budget rarely triggers.
- Means: one agent-day stays a workable batching unit for Jev 1.13, and the pilot can compare it with longer windows.

## Negative result → implications
- Would see: most bundles still exceed 32k without the budget, or the budget cuts sessions on most days.
- Means: the agent-day unit is too big for Jev 1.13. Pin Jev 1.14 (262k window), or switch the trajectory unit to a stretch of sessions or half-days.

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
