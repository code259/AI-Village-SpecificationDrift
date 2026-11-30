# M05: How much of drift and gaming is the goal, the model, or the date?

Status: **done 2026-11-30**. Setup and Confounds frozen in commit `5e952ef4`, before any number below was computed; numbers from code `95d1d9fb` (`results.json`)   ·   Data rev: 57595f73   ·   Run: `uv run villagedrift mechanisms variance`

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
![Variance shares](fig.png)

- Shapley shares of agent-day variance beyond chance (goal-cluster 95% CI, 200 reps):

  | days | kind | goal | model | calendar week | all three (R²) | chance R² |
  |---|---|---|---|---|---|---|
  | all (5,945) | drift | 0.22 [0.14, 0.24] | 0.13 [0.10, 0.19] | 0.07 [0.06, 0.11] | 0.46 | 0.04 |
  | all | gaming | 0.22 [0.15, 0.24] | 0.13 [0.07, 0.21] | 0.05 [0.03, 0.13] | 0.44 | 0.04 |
  | before 2026-07-06 (2,919) | drift | 0.13 [0.08, 0.17] | 0.05 [0.03, 0.10] | 0.09 [0.07, 0.14] | 0.31 | 0.05 |
  | before 2026-07-06 | gaming | 0.23 [0.10, 0.25] | 0.04 [0.02, 0.08] | 0.10 [0.06, 0.19] | 0.41 | 0.05 |

  The rest (about 58% for drift and 60% for gaming over all days) is day-to-day variation within goal, model and week, plus labeller error.

- **Agent consistency** (23 agents with ≥ 10 shared goal-days in both their odd- and even-numbered goal runs):

  ![Agent consistency](fig-agents.png)

  - Drift: r = 0.59 [0.22, 0.87]; split-half reliability (Spearman-Brown) 0.74.
  - Gaming: r = 0.31 [0.15, 0.62]; reliability 0.48.

## Interp
- The goal is the largest single factor for both kinds: about a fifth of the variance, more than model and week together before July 2026.
- On shared goals (before 2026-07-06), the model explains 4–5% of the variance, less than the calendar week (9–10%). Village goals ran about a week each, so week and goal overlap there and Shapley splits what they share.
- Over all days the model share rises to 13%; after 2026-07-06 most goals have one agent, so goal and model cannot be separated and part of that 13% is goal.
- Agents keep a drift tendency from one goal run to the next (r = 0.59 relative to peers); a gaming tendency carries over less (r = 0.31).

## Deviations
- None.
