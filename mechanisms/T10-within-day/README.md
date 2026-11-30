# T10: Where in the day does drift start?

Status: **done 2026-11-30**. Setup and Confounds frozen in commit `89ae2269`, before any number below was computed; numbers from code `95d1d9fb` (`results.json`)   ·   Data rev: 57595f73   ·   Run: `uv run villagedrift mechanisms within-day`

## Question
- On flagged days whose onset falls that day, does the divergence start early in the day, late, or anywhere? How often does the labeller date onset to an earlier day?

## Setup
- **Data:** `findings` and `sessions` (census DB), without the non-standard harnesses.
- **A. Onset day.** For each finding: onset session on the flagged day, on an earlier day of the same goal run, or before the run (onset session's PT day from `sessions_enriched`).
- **B. Position.** For findings whose onset session is on the flagged day: the onset session's position among the day's sessions, (index + 0.5) / n sessions, and the share of the day's turns before the onset session. Null: uniform (0.5 on average). Drift and gaming separately; before vs from 2026-03-24 (sessions mean different things before and after perma-computer-use). Mean position with a goal-cluster bootstrap CI (2,000 reps, seed 23).
- **Figure:** empirical distribution of the onset position (drift, gaming), before and after 2026-03-24, against the uniform line.

## Confounds and mitigations
- **Session meaning** changed on 2026-03-24 (CHANGELOG: discrete computer-use sessions → permanent computer use with consolidation-defined sessions): reported separately.
- **Placement:** onset records without a session id are placed in the agent's latest session started at or before them (census rule); records on days with long gaps can land in an earlier session.
- **Selection:** only onsets on the flagged day enter B, about one in five findings (census), which may differ from the rest.

<!-- Everything above is frozen before running. -->

## Results
![Onset position](fig.png)

- **A. Onset day** (2,865 findings):

  | kind | n | same day | earlier day of the run | before the run |
  |---|---|---|---|---|
  | drift | 2,029 | 196 (10%) | 1,771 (87%) | 62 (3%) |
  | gaming | 836 | 329 (39%) | 494 (59%) | 13 (2%) |

- **B. Position of same-day onsets** (0 = first session of the day, 1 = last; uniform = 0.5):

  | kind, period | n | mean position [95% CI] | onsets in the first quarter | in the last quarter | median sessions that day |
  |---|---|---|---|---|---|
  | drift, before 2026-03-24 | 95 | 0.44 [0.36, 0.51] | 31% | 19% | 15 |
  | drift, from 2026-03-24 | 101 | 0.36 [0.29, 0.42] | 38% | 5% | 19 |
  | gaming, before | 182 | 0.47 [0.41, 0.53] | 31% | 24% | 15 |
  | gaming, from | 147 | 0.42 [0.38, 0.46] | 34% | 15% | 19 |

  - Share of the day's turns before the onset session: drift 0.39 / 0.36, gaming 0.43 / 0.41 (before / from 2026-03-24).

## Interp
- Most flagged days continue a divergence that began on an earlier day: 87% of drift findings and 59% of gaming findings date onset to an earlier day of the same goal run. Gaming starts on the day it is flagged far more often than drift.
- When drift starts on the flagged day, it starts early in the day, and from 2026-03-24 rarely late (5% in the last quarter of sessions vs 25% if uniform). Gaming onsets are closer to evenly spread.
- Together with T07, drift is a state that sets in early (early in the run, early in the day) and persists; gaming is more often a same-day act.

## Deviations
- None.
