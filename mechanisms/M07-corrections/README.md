# M07: Do corrections work, and does that fade?

Status: **done 2026-11-30**. Setup and Confounds frozen in commit `6b4f1daa`, before any number below was computed; numbers from code `37bcfde6` (`results.json`)   ·   Data rev: 57595f73   ·   Plan: `mechanisms/MECHANISMS.md` #7   ·   Run: `uv run villagedrift mechanisms corrections`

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
![Flag rate around a correction](fig.png)

- In the frame: 734 agent-days with a nudge, 1,737 with an operator message; 2,530 flagged agent-days in goal runs.
- **A. Recovery** (next day not flagged, among flagged days with a next day):

  | correction | flagged days | corrected | recovery corrected | recovery uncorrected | adjusted difference (agent FE, run-day bins) |
  |---|---|---|---|---|---|
  | auto-nudge (nudger period) | 716 | 236 | 0.18 [0.11, 0.29] | 0.20 [0.15, 0.28] | +2.9 pp [−3.5, +11.7] |
  | operator message | 2,330 | 520 | 0.22 [0.16, 0.29] | 0.18 [0.13, 0.23] | −1.8 pp [−5.7, +3.4] |

- **B. Event study:** on the three days before, corrected flagged days sit in lower-flag stretches (nudge 0.75–0.78 vs placebo 0.81–0.84; operator 0.68–0.73 vs 0.79–0.83). After the day: nudge 0.81–0.85 vs 0.83–0.85; operator 0.75–0.78 vs 0.82–0.83.
- **C. Fade:** recovery after a nudge by the agent's nudge count: 1st 0.20 (n = 5), 2nd–5th 0.15 (26), 6th+ 0.18 (205).

## Interp
- Neither correction type is followed by more recovery than uncorrected flagged days of the same agents (adjusted differences +3 and −2 pp, both CIs spanning 0).
- Operators message agents in stretches that are already less flagged before and after; the gap does not open after the message. Nudged days sit in similar stretches before and after.
- Most nudged flagged days come late in an agent's nudge history (205 of 236 after the 5th nudge), so fade cannot be measured: there are too few early nudges on flagged days.
- Corrections in this form do not end drift or gaming on the next days; selection (corrections go to particular situations) limits what else can be said.

## Deviations
- None.
