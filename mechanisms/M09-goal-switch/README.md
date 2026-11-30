# M09: Does drift carry over when the goal changes?

Status: **Setup and Confounds frozen 2026-11-30**, before any number below was computed   ·   Data rev: 57595f73   ·   Plan: `mechanisms/MECHANISMS.md` #9   ·   Run: `uv run villagedrift mechanisms goal-switch`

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

## Interp

## Deviations
