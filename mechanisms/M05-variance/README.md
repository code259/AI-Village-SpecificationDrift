# M05: How much of drift and gaming is the goal, the model, or the date?

Status: **Setup and Confounds frozen 2026-11-30**, before any number below was computed   ·   Data rev: 57595f73   ·   Run: `uv run villagedrift mechanisms variance`

## Question
- Of the variation in whether an agent-day is flagged, how much goes with the goal, the model and the calendar week, and do agents keep a consistent tendency across goals?

## Setup
- **Data:** `agent_days` without the non-standard harnesses (n = 5,945); drift and gaming separately.
- **A. Variance shares.** Linear probability models with every subset of three fixed-effect factors (goal key, model, calendar week), fitted by alternating projections. R² of each subset minus its chance R² (mean over 100 permutations of the factors' labels across rows). Shapley shares of the excess R² over the three factors; the rest is unexplained (day-level noise and labeller error). CIs: goal-cluster bootstrap, 200 reps (each needs 8 fits and 800 permutation fits are not repeated: the chance R² is taken from the full data).
- **B. Agent consistency.** For each agent, its days' difference from same-goal, same-day peers (M03), averaged separately over its odd- and even-numbered goal runs (in run order). Pearson correlation across agents with at least 10 shared days on each side, with the Spearman-Brown corrected reliability; bootstrap over agents.
- **Figures:** (1) stacked bars of the Shapley shares for drift and gaming; (2) agents' odd-run vs even-run differences.

## Confounds and mitigations
- **Goal and model overlap:** from 2026-07-06 most goals have one agent, so goal and model shares cannot be told apart there; Shapley splits shared variance evenly. Also reported: the shares on days before 2026-07-06 only, where goals were shared.
- **Many levels:** 87 goals, 55 models, ~85 weeks; fixed effects with many levels pick up chance variance, which the permutation baseline removes.
- **Labeller error** is part of "unexplained".

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
