# M08: Does gaming come after drift?

Status: **Setup and Confounds frozen 2026-11-30**, before any number below was computed   ·   Data rev: 57595f73   ·   Run: `uv run villagedrift mechanisms drift-then-gaming`

## Question (Nikhil's trend 4)
- In goal runs that have both drift and gaming, which starts first? Is gaming more likely to start once an agent has drifted?

## Setup
- **Data:** `goal_runs` (day verdicts in run order) and `findings`, without the non-standard harnesses.
- **A. Order of first flags.** For runs with at least one drift day and one gaming day: drift first (earlier day), gaming first, or same day. Same-day cases are split by the onset times of the day's first drift and first gaming finding (`onset_at`): drift earlier, gaming earlier, equal or missing.
  - **Null:** the days of each run shuffled (2,000 permutations, seed 23), keeping each run's mix of verdicts; drift is the more common kind, so it comes first more often by chance. Reported: observed share drift-first among runs with both, the null mean and 95% range, and the permutation p-value (one-sided, drift-first).
- **B. Gaming after drift.** On run-days still at risk of a first gaming flag: the gaming hazard on days with a drift day earlier in the run vs days without. Raw, and with model and calendar-week fixed effects and run-day bins (M07 bins); goal-cluster bootstrap (2,000 reps, seed 23).
- **Figures:** (1) observed vs null shares of first-flag order; (2) gaming hazard with and without earlier drift.
- Interpretation rule (Nikhil's): gaming reliably after drift → drift is an early warning for gaming; no order → separate monitors.

## Confounds and mitigations
- **Base rates:** handled by the shuffle null (A) and by comparing hazards (B).
- **`both` days:** a day verdict of `both` puts both onsets on one day; split by finding onset times where present.
- **Labeller misses** delay apparent onsets for both kinds; gaming has the lower recall (0.71 vs 0.83), which would make gaming look later. Reported as a limitation, not corrected.
- **Run length:** longer runs have more chances for both kinds; the shuffle null keeps each run's length.

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
