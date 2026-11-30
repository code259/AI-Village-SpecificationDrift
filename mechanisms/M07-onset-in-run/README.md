# M07: When does drift start within a goal run?

Status: **done 2026-11-30**. Setup and Confounds frozen in commit `5e952ef4`, before any number below was computed; numbers from code `95d1d9fb` (`results.json`)   ·   Data rev: 57595f73   ·   Run: `uv run villagedrift mechanisms onset`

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
![Hazard by run day](fig.png)

- 583 runs (non-standard harnesses excluded). Hazard = per-day chance of the run's first flag among runs not yet flagged; for individual runs, the per-day rate within each run week. Full table with runs at risk: `results.json`.
- **Village goals** (537 runs):

  | run day | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8+ |
  |---|---|---|---|---|---|---|---|---|
  | drift | 0.15 [0.10, 0.21] | 0.11 | 0.11 | 0.09 | 0.07 | 0.09 | 0.17 | 0.05 |
  | gaming | 0.15 [0.09, 0.21] | 0.05 | 0.08 | 0.04 | 0.04 | 0.03 | 0.12 | 0.04 |
  | runs at risk (drift) | 537 | 413 | 357 | 283 | 231 | 56 | 46 | 210 run-days |

  - With calendar-week and model effects, day 1: drift 0.13, gaming 0.14; the shape is unchanged.
  - Days 6–7 rest on 46–75 runs (CIs up to 0.42).
- **Individual goals** (46 runs at risk of drift; per-day rate within each run week):
  - Drift: week 1 0.11 [0.06, 0.17], week 2 0.06, week 3 0.03, weeks 4–7 0.02–0.09, weeks 8–16 no first flags (4 runs still unflagged), after week 16 one.
  - Gaming: week 1 0.07 [0.03, 0.11], week 2 0.03, then 0–0.02; 11 runs never flagged for gaming through week 16.
  - Runs that started after 2026-07-06 (25 runs, later joiners): drift first flags 12 of 100 run-days in week 1, 4 of 51 in week 2, 2 of 37 in week 3.
  - Week-1 drift rate before vs after the kickoff fix (2026-08-06): 0.11 (11 of 103 run-days) vs 0.12 (9 of 77).
- **Where the labeller put the onset** of each run's first drift finding (274 runs): on the flagged day 126 (46%), an earlier day of the same run 123 (45%), before the run started 25 (9%).

## Interp
- By Nikhil's rule this is mostly misreading at kickoff, not decay: the chance of a first flag is highest on day 1 (about 15% for both kinds on weekly goals) and falls after; on months-long individual goals most runs that drift do so in the first weeks, and almost none start after week 7.
- Gaming is more front-loaded than drift: on weekly goals its hazard drops by two thirds after day 1, drift's by a third.
- The labeller often dates onset before the first flagged day (54% of runs), which moves onset even earlier.
- The front-loading is not the kickoff-timing bug (week-1 rates are the same before and after the fix) and appears for runs that started later, so it is not tied to 2026-07-06.
- M02's rise in drift through the individual-goal era is therefore not decay within runs: the runs flag early and stay flagged (M04: recovery 0.20).

## Deviations
- **Adjusted hazard for individual runs not shown.** Run week and calendar week move together (most runs start 2026-07-06), and the adjusted estimates are unstable (−0.17 to 0.48 per day); they stay in `results.json`, and the figure shows the raw hazard only for individual runs. The later-joiner check is the frozen alternative.
- **Kickoff-timing check is for week 1, not day 0:** individual runs are binned by week, so the comparison uses the first five active days.
