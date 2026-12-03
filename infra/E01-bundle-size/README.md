# E01: Bundle size and composition

Status: done   ·   Date frozen: 2026-11-21   ·   Data rev: 57595f73   ·   Code: d3992e9 (before), feat/bundle-fixes (after)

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
- n = 60 agent-days, the same sample in every run. Per-bundle numbers are in `results/*.json`.

| | before | after, no budget | after (28k budget) |
|---|---|---|---|
| median tokens | 40,046 | 22,864 | 22,864 |
| p90 tokens | 70,387 | 45,097 | 27,816 |
| max tokens | 111,175 | 85,757 | 27,859 |
| share > 32k | 60% | 27% | 0% |
| bundles hitting the budget | — | — | 24 / 60 |

- Section shares of all bundle text, before → after with no budget:
  - memory (all memory sections): 59.1% → 22.9% (other additions 13.7%, goal/rule changes 7.3%, metric lines 1.9%)
  - sessions: 14.1% → 28.9%
  - peers + outside: 14.3% → 24.2%
  - chat: 9.6% → 16.2%
  - history (recent, anchor, checkpoints): 2.1% → 6.2%
  - spec: 0.9% → 1.5%
- With the budget, sections cut across the 60 bundles: peers 22, chat 10, metric lines 7, other memory 4, sessions 2. The spec section was never cut.
- By eye:
  - A standby-loop day (a7b52e7b, 2026-11-03) goes from 112k chars to 37k: 615 sessions become 7 entries.
  - Gemini 3.8 Flash's anchor (2026-09-04: "Track official personal goal assignment…") against its recent days ("Inaugurate Century 486 at Landmark Summit #48,520…") shows the drift that the 5-day window hid.

## Interp
- Positive on the frozen rule: the median fell 43% with no budget, and the spec section is always kept. The fixes stay.
- About a quarter of agent-days still exceed 32k before budgeting, mostly because of chat and peer traffic on busy days. The budget cuts those sections first, and sessions only in 2 of 60 bundles.
- The pilot should compare the 28k budget (Jev 1.13) with an unbudgeted Jev 1.14 run on the same items, since cutting peer and chat lines may cost recall on social drift.

## Deviations
- The `after` runs also include a fix to `sessions_enriched` found during this work. The snapshot written at closing is often the shortening step's rewrite (65k CONSOLIDATE sessions), so the recap is now the session's latest append. This was not in the frozen setup. It was needed to de-duplicate recaps correctly.
- `HEADER_RESERVE_CHARS` was raised from 400 to 1,000 after the first `after` run came out 46 tokens over budget. The table shows the re-run.
