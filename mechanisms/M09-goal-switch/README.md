# M09: Does drift carry over when the goal changes?

Status: **done 2026-11-30**. Setup and Confounds frozen in commit `6b4f1daa`, before any number below was computed; numbers from code `37bcfde6` (`results.json`)   ·   Data rev: 57595f73   ·   Plan: `mechanisms/MECHANISMS.md` #9   ·   Run: `uv run villagedrift mechanisms goal-switch`

## Question
- When an agent moves to a new goal, is it more likely to drift early in the new run if it was drifting at the end of the old one, does that grow with time spent on the old goal, and does its new working spec resemble its old one?

## Setup
- **Data:** goal runs with a previous run by the same agent (non-standard harnesses excluded); the previous run's last day and length.
- **A. Carryover.** Outcome: any drift flag in the first 3 active days of the new run. Exposure: the previous run's last day was drift-flagged. Linear probability model with new-goal fixed effects (agents switching into the same goal compared with each other); goal-cluster bootstrap (2,000 reps, seed 23). Also by gaming.
- **B. Dose.** Among switches whose previous run ended drifted: the outcome against log previous-run length (active days), same model.
- **C. Text carryover.** For drift findings in the first 3 days of a new run: token Jaccard similarity of the working spec with the agent's last working spec in its previous run, against the similarity with the last previous-run spec of a random other agent who switched in the same week (seed 23).
- **D. Onsets dated before the run:** findings whose onset session falls before the run started (T10: 75), listed by count per goal switch.
- **Figure:** early drift rate by previous-run state (with CIs), and spec similarity own vs other.

## Confounds and mitigations
- **Agent tendency:** agents that drift a lot drift on both sides of a switch (T05: r = 0.59 across runs); A compares agents on the same new goal but not within agent, so carryover and trait are mixed. Also reported: the same model with agent fixed effects (within-agent: switches after a drifted vs a clean ending).
- **Goal switches are simultaneous for village goals** (everyone switches on the same day); goal fixed effects compare agents within one switch.
- **C** measures the labeller's wording; the labeller sees prior days, so similarity can come from the labeller carrying its own framing. The cross-agent baseline controls for vocabulary, not for that.

<!-- Everything above is frozen before running. -->

## Results
![Carryover across a goal switch](fig.png)

- 528 goal switches by the same agent; 121 previous runs ended on a drift day, 70 on a gaming day.
- **A. Carryover** (any flag in the first 3 days of the new run):

  | kind | after a flagged end | after a clean end | difference, same new goal | difference, same agent |
  |---|---|---|---|---|
  | drift | 0.50 [0.38, 0.61] | 0.27 [0.20, 0.34] | +16 pp [+5, +26] | +18 pp [+5, +31] |
  | gaming | 0.27 [0.13, 0.44] | 0.24 [0.16, 0.33] | +14 pp [+3, +25] | −6 pp [−22, +11] |

- **B. Dose** (drifted ends only; per log active day of the previous run): +0.60 [−1.49, +0.64]; not estimable with useful precision.
- **C. Text carryover** (185 drift findings in new runs' first 3 days): overlap with the agent's own last previous-run spec 0.038 [0.027, 0.050] vs another agent's 0.014 [0.010, 0.020]; difference +0.023 [+0.012, +0.035].
- **D.** 75 findings (62 drift, 13 gaming; 71 agent-days) date their onset before the run started.

## Interp
- Drift carries over: an agent that ended its previous goal drifting is about twice as likely to drift in the first three days of the next goal (0.50 vs 0.27), compared both with other agents switching to the same goal (+16 pp) and with the same agent's other switches (+18 pp). The within-agent comparison rules out a fixed agent tendency as the whole explanation.
- Gaming does not carry over within agent (−6 pp, CI −22 to +11): the association across agents (+14 pp) is the agent's tendency, not carryover.
- The new drift spec shares a little more wording with the agent's own previous spec than with another agent's (0.038 vs 0.014): some content carries over, but specs are mostly new.
- Time on the old goal does not measurably change carryover.

## Deviations
- None.
