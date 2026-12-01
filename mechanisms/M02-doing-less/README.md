# M02: Drift toward doing less (mechanism 2)

Status: **setup frozen; not run.**   ·   Plan: `mechanisms/MECHANISMS.md` §2   ·   Codes: `M00-finding-codes`

## Question
- What share of drift is contraction (waiting, holding, polling, stopping, declaring done early) rather than expansion (other or extra work)?
- Does the share change across model generations? Does contraction follow an operator message? Does contraction drift persist longer than expansion drift?

## Setup
- **Codes:** M00 final codes (`M00-finding-codes/final_codes.json`), used only if the attribute passes M00's frozen validation rule (κ ≥ 0.6 and above the keyword baseline; 0.4–0.6: used with the error rates stated next to each number; below 0.4: this mechanism is reported as not measurable this way). Positive = final code positive (`unclear` counts as not positive); every share is also given at the strict and lenient bounds (both passes / either pass positive).
- **Data:** census findings of the standard harnesses (one finding per agent-day per kind); goal runs from `goal_runs`. Bootstrap: 2,000 reps, seed 23, clustered by goal key.
- **Unit:** drift findings with `direction` coded (contraction vs the rest).
- **Share:** contraction among drift findings, with bounds.
- **Generations:** per model, contraction share against the model's release date (snapshot date in the model string, else first day in the census, as T04). Slope per year: linear probability over findings (raw), and with goal fixed effects (models compared on the same goal).
- **After an operator message:** drift findings on a day with an operator message to that agent on the same or the 3 previous calendar days (`spec_assignments.operator_event_ids`, as M07), vs other drift findings. Difference with agent fixed effects.
- **Persistence:** next active day in the run also drift, for contraction vs expansion drift days; difference with agent fixed effects and run-position bins (as M07/M08).
- **Figure:** contraction share by model against release date (dot size = findings); persistence by direction.

## Confounds and mitigations
- **Contamination (from the plan):** per-model drift rates were seen before this test (T03, T04), so the generation question is not blind.
- **Generation vs calendar time:** newer models arrive later, when goals and scaffold differ; the goal fixed-effects slope compares models on the same goal. A slope that disappears under goal fixed effects is reported as confounded.
- **Operator messages target trouble:** operators write when something is already wrong, so a difference is association, not effect (M07 found no recovery effect of operator messages). "Caution" is not coded; any operator message counts. Refusals are not in the data and are not tested.
- **Persistence depends on the agent:** agent fixed effects; position in run controlled by bins.
- **Scaffold changes** (`scaffold_events`): the auto-nudger (2026-02-13 to 2026-08-20) asks idle agents to act, which could cut contraction; contraction share inside vs outside the nudger period is reported as a check.

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
