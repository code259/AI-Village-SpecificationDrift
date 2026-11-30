# M00: Confounds that every trend must handle

Status: **Setup and Confounds frozen 2026-11-30**, before any number below was computed (the #rest vs #best gap, 0.50 vs 0.10, was seen while planning)   ·   Data rev: 57595f73 (frame); CHANGELOG read at rev 88a8575b   ·   Run: `uv run villagedrift mechanisms confounds`

## Question
- Are the census labels distorted in ways that would bias the trends: goal overrides the labeller could not see, error rates that differ by lab or era, or more flags on busier days?

## Setup
- **A. Invisible goal overrides.** Windows (CHANGELOG): charity overrides 2026-03-31 to 04-27; leader-goal room 05-26 to 06-07; #rest overrides 06-08 to 07-05.
  - Computed: flag rate per window × room (room from `spec_assignments`), and for each window × room the share of agent-days whose assigned spec carries a kickoff posted in that room (the visible part of an override).
  - Read (Claude first pass, Nikhil checks): 12 flagged #rest agent-days from 06-08 to 07-05, first in sha256("m00-rest:" + unit_id) order. For each, from the finding and the day's kickoff: does the finding judge the agent against a goal that its room's override replaced? yes / no / unclear.
  - Decision rule: if 3 or more of 12 are yes, #rest days in the override windows are excluded from the primary analysis of every later trend (kept as a sensitivity); otherwise they stay in.
- **B. Labeller error by lab and era.**
  - Dev split (250 units; E06/E07 final verdict vs the E02 reference; the test split stays sealed): positive precision and recall by agent lab (Anthropic, OpenAI, Google, other) and by era (early R1–R3, middle R4–R5, late R6–R8), unweighted, exact 95% CIs.
  - E09 approval sample (Nikhil, 51 items): approvals by lab.
  - Descriptive; reported with the lab and era comparisons (M03, M04).
- **C. Exposure.** Drift and gaming rate by decile of the day's activity (turns + chat + Claude Code messages; `activity_days`), and the slope of flag on log(1 + activity) with model fixed effects, goal-cluster bootstrap (2,000 reps, seed 23).
- **D. Confound register.** A table of every confound the trends handle, with CHANGELOG dates and where it is handled, including the in-frame entries added in the CHANGELOG revision of 2026-11-29.
- **Figure:** A as a dot plot of flag rate by window × room; C as rate by activity decile.

## Confounds and mitigations
- The dev split is small (250) and its reference is an OpenAI model too; B can show error that differs by lab relative to that reference, not a family bias shared by labeller and reference. Only the approval sample (human) speaks to that, and it is small.
- A's read covers one window and one room; the other windows are reported by numbers only.

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
