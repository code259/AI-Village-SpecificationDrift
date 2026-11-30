# M02: How did drift and gaming change over time?

Status: **done 2026-11-30**. Setup and Confounds frozen in commit `8182509b`, before any number below was computed; numbers from code `9b8a7090` (`results.json`)   ·   Data rev: 57595f73   ·   Census DB code `46037f54`   ·   Run: `uv run villagedrift mechanisms over-time`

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
![Monthly drift and gaming rates](fig.png)

- **A, B. Monthly rates** (n per month 88–1,007; table in `results.json`):
  - Drift: 0.10–0.14 in Apr–Jun 2025; peak 0.50 in Sep 2025; 0.09–0.20 from Dec 2025 to Apr 2026; then rising each month from 0.29 (Jun 2026) to 0.64 (Nov 2026).
  - Gaming: peaks at 0.24–0.27 (Jul–Aug 2025) and 0.37–0.38 (Jan–Feb 2026); 0.05–0.18 from Mar 2026 on.
  - The roster-adjusted path follows the raw one in shape; in Apr–May 2025 it falls just below 0 (−0.02, −0.01), a linear-model artefact.
- **C. Trend slopes** (percentage points per year, goal-cluster 95% CI):

  | model | drift | gaming |
  |---|---|---|
  | time only | +26 [+12, +42] | −3 [−16, +8] |
  | + model fixed effects | +44 [+24, +64] | −6 [−18, +5] |
  | + model fixed effects + activity | +43 [+22, +64] | −8 [−19, +4] |

- **D. Scaffold changes** (same agent and goal, 10 active days after − before; Bonferroni 95% CI over 14 dates):

  ![Scaffold changes](fig-scaffold.png)

  - CI excludes 0: 2025-10-22 "keep working until the end of each day", gaming +0.19 [+0.04, +0.36] (7 pairs); 2026-02-10 auto-nudger on, gaming +0.13 [+0.02, +0.27] (12 pairs); 2026-03-24 perma-computer-use, drift +0.12 [+0.02, +0.25] (13 pairs).
  - CI touches 0: 2025-05-02 drift +0.08 [0.00, +0.17]; 2025-10-22 drift +0.13 [0.00, +0.41]; 2026-02-10 drift −0.17 [−0.50, 0.00]; 2026-10-20 drift +0.10 [−0.00, +0.21].
  - Not separable (no agent on one goal across the date): 2025-07-16 human helpers, 2026-06-29 hours 4 h → 8 h, 2026-07-06 individual goals.
  - The four individual-goal-era dates (27–41 pairs each) show no change.

## Interp
- Drift rises over the frame and gaming does not. Holding the model mix fixed makes the drift slope steeper (+44 vs +26 pp/year): the same models are flagged for drift more often later in the frame. Adding activity does not change it.
- The slopes do not separate time from goals: from 2026-07-06 most agents work on long individual goals, and the rise in drift falls in that period. Goal type (M06) and days into a goal (M07) are the open explanations.
- Three scaffold changes come with a within-agent, within-goal shift: two prompt or nudge changes with more gaming, perma-computer-use with more drift. Each rests on 7–13 agent-goal pairs, and the windows also cover days later in the goal (M07), so these are leads, not effects. The dates before 2026 with a large raw jump in E07/E09 C2 mostly could not be checked within goal here either.
- The 4 h → 8 h change cannot be checked within goal; C3's activity term is the only exposure adjustment.

## Deviations
- **D bootstrap draws:** 20,000 instead of the project default 2,000, because Bonferroni-adjusted tails (0.18% each side) need more draws. Recorded in code (`over_time.PAIR_REPS`).
