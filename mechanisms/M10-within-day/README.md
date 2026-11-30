# M10: Where in the day does drift start?

Status: **Setup and Confounds frozen 2026-11-30**, before any number below was computed   ·   Data rev: 57595f73   ·   Run: `uv run villagedrift mechanisms within-day`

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

## Interp

## Deviations
