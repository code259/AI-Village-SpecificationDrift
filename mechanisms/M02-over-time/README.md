# M02: How did drift and gaming change over time?

Status: **Setup and Confounds frozen 2026-11-29**, before any number below was computed   ·   Data rev: 57595f73   ·   Census DB code `46037f54`   ·   Run: `uv run villagedrift mechanisms over-time`

## Question
- How did the drift and gaming rates move from April 2025 to November 2026, how much of that movement is the changing roster of models, and did any scaffold change shift them?

## Setup
- **Data:** `agent_days` (n = 6,000; labelled rates, `cant_tell` as not flagged). Activity per day from `activity_days`: turns + chat messages + Claude Code messages.
- **A. Monthly rates.** Per calendar month: drift and gaming rate, with a 95% cluster-bootstrap CI over the goal keys active that month (2,000 reps, seed 23).
- **B. Roster-adjusted monthly rates.** Linear probability model on agent-days: flag ~ month + model fixed effects. The month effects (re-centred on the overall rate) show the path with the mix of models held fixed. Same bootstrap, over goal keys across the frame.
- **C. Trend slopes** (percentage points per year), each with a goal-cluster bootstrap CI:
  1. flag ~ time;
  2. + model fixed effects (the same models over time);
  3. + model fixed effects + log(1 + activity count) (exposure).
- **D. Scaffold changes.** For each change in the list below: the within-agent, within-goal difference in flag rate, after minus before, over each agent's last 10 active days before and first 10 on or after the date, using only (agent, goal key) pairs with days on both sides. Weighted by pair days; bootstrap over pairs; Bonferroni-adjusted 95% CIs (14 dates). A date with no such pair is reported as not separable from the goal change.
  - Dates (CHANGELOG): 2025-05-02 chat while on computer; 2025-07-16 human use; 2025-09-30 Claude thinking re-enabled; 2025-10-22 "keep working until the end of each day"; 2025-12-04 "don't do nothing"; 2026-02-10 auto-nudger on; 2026-02-25 rooms; 2026-03-24 perma-computer-use; 2026-06-29 hours 4 h → 8 h and GitLab; 2026-07-06 individual goals; 2026-08-20 auto-nudger off; 2026-09-17 atomic consolidation; 2026-10-05 memory rework; 2026-10-20 `pause` removed.
- **Figures:** (1) monthly drift and gaming rates, raw and roster-adjusted, with scaffold-change dates marked on the time axis and the individual-goal era shaded; (2) a forest plot of the scaffold-change differences.
- Descriptive; no decision rule. Rates are as labelled: the M01 correction is a constant factor and does not change a trend; error rates that differ by era are checked in M00.

## Confounds and mitigations
- **Goals change with time.** Village goals change about weekly, so the monthly rate is largely which goals ran. B and C hold the model mix fixed but not the goal; goal fixed effects would absorb most of the time variation, since each goal occupies one stretch of time. D compares within agent and goal.
- **Roster.** Models joined and left over the frame (CHANGELOG roster). B and C2–C3 hold the model mix fixed.
- **Exposure.** Village hours changed (4 h to 8 h/day on 2026-06-29, plus temporary changes); C3 adds activity.
- **Within-goal time.** Inside a goal, days later in the goal may flag more (M07); D's before and after windows confound the change with time into the goal.
- **Several changes on nearby dates** (e.g. 2026-03-11 to 03-24): D attributes a difference to the named date only.
- **Multiple comparisons:** Bonferroni over the 14 dates.
- **Seen before freezing:** the E07 scaffold-discontinuity control and the E09 C2 reads (21 of 103 changelog dates with a raw jump; 9 of 10 checkable dates with no within-goal change).

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
