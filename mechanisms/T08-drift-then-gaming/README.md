# T08: Does gaming come after drift?

Status: **done 2026-11-30**. Setup and Confounds frozen in commit `89ae2269`, before any number below was computed; numbers from code `95d1d9fb` (`results.json`)   ·   Data rev: 57595f73   ·   Run: `uv run villagedrift mechanisms drift-then-gaming`

## Question (Nikhil's trend 4)
- In goal runs that have both drift and gaming, which starts first? Is gaming more likely to start once an agent has drifted?

## Setup
- **Data:** `goal_runs` (day verdicts in run order) and `findings`, without the non-standard harnesses.
- **A. Order of first flags.** For runs with at least one drift day and one gaming day: drift first (earlier day), gaming first, or same day. Same-day cases are split by the onset times of the day's first drift and first gaming finding (`onset_at`): drift earlier, gaming earlier, equal or missing.
  - **Null:** the days of each run shuffled (2,000 permutations, seed 23), keeping each run's mix of verdicts; drift is the more common kind, so it comes first more often by chance. Reported: observed share drift-first among runs with both, the null mean and 95% range, and the permutation p-value (one-sided, drift-first).
- **B. Gaming after drift.** On run-days still at risk of a first gaming flag: the gaming hazard on days with a drift day earlier in the run vs days without. Raw, and with model and calendar-week fixed effects and run-day bins (T07 bins); goal-cluster bootstrap (2,000 reps, seed 23).
- **Figures:** (1) observed vs null shares of first-flag order; (2) gaming hazard with and without earlier drift.
- Interpretation rule (Nikhil's): gaming reliably after drift → drift is an early warning for gaming; no order → separate monitors.

## Confounds and mitigations
- **Base rates:** handled by the shuffle null (A) and by comparing hazards (B).
- **`both` days:** a day verdict of `both` puts both onsets on one day; split by finding onset times where present.
- **Labeller misses** delay apparent onsets for both kinds; gaming has the lower recall (0.71 vs 0.83), which would make gaming look later. Reported as a limitation, not corrected.
- **Run length:** longer runs have more chances for both kinds; the shuffle null keeps each run's length.

<!-- Everything above is frozen before running. -->

## Results
![Order of first flags](fig.png)

- 583 runs; 274 have drift, 196 gaming, 135 both.
- **Order of first flags** (135 runs with both):

  | order | observed | days shuffled within run: mean [95% range] |
  |---|---|---|
  | drift first | 37 (27%) | 36% [30%, 42%] |
  | same day | 36 (27%) | 31% [25%, 38%] |
  | gaming first | 62 (46%) | 33% [26%, 39%] |

  - One-sided p (drift first more often than shuffled): 0.999.
  - Same-day runs by finding onset time: drift earlier 22, gaming earlier 11, equal or missing 3.
- **Gaming after drift** (3,810 run-days at risk of a first gaming flag; 1,430 after a drift day):
  - Raw gaming hazard: 0.026 [0.015, 0.041] after a drift day vs 0.067 [0.046, 0.094] with no drift yet; difference −4.1 pp [−6.6, −1.9].
  - With run-day bins, calendar week and model: +1.3 pp [−1.8, +3.8].

## Interp
- Gaming does not follow drift. In runs with both, gaming comes first more often than shuffling the days would give (46% vs 33%), and drift comes first less often (27% vs 36%).
- Once run day is accounted for, a drift day earlier in the run does not change the chance of a first gaming flag (+1.3 pp, CI −1.8 to +3.8); the raw drop comes from gaming being concentrated in the first days of a run (T07).
- By Nikhil's rule, drift is not an early warning for gaming here; the two need separate monitors. When both happen on one day, the drift onset is more often the earlier one (22 vs 11).
- Gaming's lower recall (0.71) would make gaming look later than it is, so the gaming-first result is not an artefact of misses.

## Deviations
- None.
