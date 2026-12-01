# M02: Drift toward doing less (mechanism 2)

Status: **done.** Setup frozen in `b472255a` before running   ·   Plan: `mechanisms/MECHANISMS.md` §2   ·   Codes: `M00-finding-codes` (validated against three GPT validators; see M00)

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
![Doing less](fig.png)

- **Share of drift that is contraction:** 0.24 [0.14, 0.35]; strict–lenient 0.22–0.25; n = 2029.
- **By model release date** (41 models with ≥ 10 drift findings plotted): slope +22 pp [+2, +45] per year; with goal fixed effects +55 pp [+3, +92] per year. The models with the highest shares: claude-fable-5-1 1.00 (n = 15), claude-haiku-5-5 1.00 (n = 15), gpt-5.6-terra 0.99 (n = 85), gpt-5.6-luna 0.97 (n = 80), meta/muse-spark-1.3 0.97 (n = 35), gpt-4.1-2025-04-14 0.80 (n = 15). 12 of the 41 models are below 0.05.
- **After an operator message** (same or 3 previous days; 1010 drift findings): contraction 0.22 [0.14, 0.31] vs 0.27 [0.15, 0.39]; same agent -0 pp [-4, +3].
- **Persistence** (next active day also drift; 1873 drift days): contraction 0.77 [0.60, 0.86] vs expansion 0.81 [0.74, 0.86]; same agent -12 pp [-23, -3].
- **Auto-nudger period check:** contraction share inside 0.20 [0.09, 0.32] (n = 642) vs outside 0.26 [0.16, 0.37] (n = 1387).

## Interp
- About a quarter of drift is doing less; three quarters is doing other things.
- Contraction rises with release date, also within goal, but it comes from a minority of mostly recent models: 11 of the 41 plotted are above 0.3, and GPT-5.6 Luna, GPT-5.6 Terra and Muse Spark 1.3 are near 1.0 (n = 80, 85, 35), while most models stay well below. It is a property of particular models, not a smooth generational trend. Per-model rates were seen before (T03, T04), so this is not a blind test.
- No link to operator messages: within agent, contraction is no more common after one (−0.4 pp).
- Contraction is not stickier: the same agent's contraction drift days are less often followed by drift (−12 pp, CI −23 to −3).
- The nudger check does not show a difference larger than its CIs.

## Deviations
- None.
