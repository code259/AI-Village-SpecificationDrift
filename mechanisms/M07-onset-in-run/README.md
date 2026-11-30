# M07: When does drift start within a goal run?

Status: **Setup and Confounds frozen 2026-11-30**, before any number below was computed   ·   Data rev: 57595f73   ·   Run: `uv run villagedrift mechanisms onset`

## Question (Nikhil's trend 3)
- Does drift mostly appear in the first days on a goal (the goal misread from the start) or keep appearing as days go on (decay)? Separately for weekly village goals and months-long individual goals.

## Setup
- **Data:** `goal_runs` (595 runs; one agent's consecutive active days on one goal key) and their day verdicts, without the non-standard harnesses. Runs on shared village goals vs individual goals (goal key starts with `agent:`).
- **Hazard:** for run day k (0 = first day), the share of runs with no flag before day k that are flagged on day k, among runs still going on day k. Drift and gaming separately. Village runs: days 0–6 and 7+ pooled. Individual runs: by week of the run (days 0–4 = week 1, …) to week 16.
  - CIs: bootstrap over goal keys (2,000 reps, seed 23).
- **Adjusted hazard:** on the run-days at risk, flag ~ run-day bin + calendar week + model (linear probability model, fixed effects), bin effects re-centred on the raw hazard; same bootstrap. Individual runs mostly started on 2026-07-06, so run day and calendar date move together; the calendar-week effects separate them using agents that joined later.
- **Labelled onset:** for each run's first drift finding, where the labeller put the onset: on the flagged day, an earlier day of the same run, or before the run started.
- **Figure:** hazard by run day, two panels (village goals by day, individual goals by week), drift and gaming, raw with CI and adjusted.
- Interpretation rule (Nikhil's): most first flags in the first days → misreading at kickoff; a hazard that stays up or rises over weeks → decay.

## Confounds and mitigations
- **Calendar alignment:** handled by the calendar-week effects above; also reported for individual runs that started after 2026-07-06.
- **Kickoff timing:** before 2026-08-06, kickoff messages could land after agents had started (CHANGELOG), which can make day 0 look different; all individual runs that started on 2026-07-06 are affected. Reported: day-0 hazard for runs starting before vs after 2026-08-06.
- **Labeller misses** (recall 0.85) delay apparent onsets: a missed first flag moves onset later. This flattens an early peak rather than creating one.
- **Survivorship:** runs end at goal changes; the risk set shrinks, and late weeks rest on few runs (n at risk reported per bin).

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
