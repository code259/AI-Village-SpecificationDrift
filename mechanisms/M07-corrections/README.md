# M07: Do corrections work, and does that fade?

Status: **Setup and Confounds frozen 2026-11-30**, before any number below was computed   ·   Data rev: 57595f73   ·   Plan: `mechanisms/MECHANISMS.md` #7   ·   Run: `uv run villagedrift mechanisms corrections`

## Question
- When an agent that is drifting or gaming gets a correction (an auto-nudge or an operator message), is it less often flagged on the following days than on comparable days without a correction, and does the effect weaken with repeated corrections?

## Setup
- **Corrections:** auto-nudger messages addressed to the agent (`scaffold_events`, kind `nudge`, 2026-02-13 to 2026-08-20) and operator messages to the agent (`spec_assignments.operator_event_ids`), by agent-day.
- **Days:** agent-days in goal runs (non-standard harnesses excluded); flagged = drift or gaming.
- **A. Recovery.** Among flagged days with a next active day in the same run: next day not flagged, corrected days vs uncorrected days. Linear probability model with agent fixed effects and run-day bins (T07 bins); goal-cluster bootstrap (2,000 reps, seed 23). Nudges and operator messages separately; nudges restricted to the nudger period.
- **B. Event study.** Flag rate at k = −3…+5 active days (same run) around corrected flagged days, against uncorrected flagged days of the same agents (placebo events), both re-centred on day 0.
- **C. Fade.** Recovery after a nudge by the agent's nudge count so far (1st, 2nd–5th, 6th+), same model.
- **Figures:** event study (corrected vs placebo, by correction type); recovery by nudge count.

## Confounds and mitigations
- **Selection:** the nudger fires on idling patterns and operators step in when something goes wrong, so corrected days differ from uncorrected ones. Agent fixed effects and the placebo days of the same agents limit this; the comparison is still not randomised, and the direction of the bias is stated with the result.
- **Regression to the mean:** flagged days are followed by fewer flags anyway (recovery 0.20 in T04); comparing with uncorrected flagged days handles this.
- **Nudger period** overlaps rooms, perma-computer-use and goals of that time; within-agent comparison and the restriction to the period limit that.

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
