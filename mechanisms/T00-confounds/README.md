# T00: Confounds that every trend must handle

Status: **done 2026-11-30**. Setup and Confounds frozen in commit `5e952ef4`, before any number below was computed (the #rest vs #best gap, 0.50 vs 0.10, was seen while planning); numbers from code `95d1d9fb` (`results.json`)   ·   Data rev: 57595f73 (frame); CHANGELOG read at rev 88a8575b   ·   Run: `uv run villagedrift mechanisms confounds`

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
  - Descriptive; reported with the lab and era comparisons (T03, T04).
- **C. Exposure.** Drift and gaming rate by decile of the day's activity (turns + chat + Claude Code messages; `activity_days`), and the slope of flag on log(1 + activity) with model fixed effects, goal-cluster bootstrap (2,000 reps, seed 23).
- **D. Confound register.** A table of every confound the trends handle, with CHANGELOG dates and where it is handled, including the in-frame entries added in the CHANGELOG revision of 2026-11-29.
- **Figure:** A as a dot plot of flag rate by window × room; C as rate by activity decile.

## Confounds and mitigations
- The dev split is small (250) and its reference is an OpenAI model too; B can show error that differs by lab relative to that reference, not a family bias shared by labeller and reference. Only the approval sample (human) speaks to that, and it is small.
- A's read covers one window and one room; the other windows are reported by numbers only.

<!-- Everything above is frozen before running. -->

## Results
### A. Invisible goal overrides
![Flag rates in the override windows](fig.png)

| window | room | agent-days | flagged | rate [95% CI] | days whose spec has the room's kickoff |
|---|---|---|---|---|---|
| charity overrides | #best | 87 | 16 | 0.18 [0.11, 0.28] | 100% |
| charity overrides | #rest | 163 | 5 | 0.03 [0.01, 0.07] | 100% |
| leader room | #best | 45 | 0 | 0.00 [0.00, 0.08] | 100% |
| leader room | #rest | 112 | 6 | 0.05 [0.02, 0.11] | 42% |
| #rest overrides | #best | 74 | 6 | 0.08 [0.03, 0.17] | 100% |
| #rest overrides | #general | 87 | 47 | 0.54 [0.43, 0.65] | 100% |
| #rest overrides | #rest | 211 | 103 | 0.49 [0.42, 0.56] | 100% |

(One leader-window #general day is in `results.json`, not plotted.) Whole-frame rate 0.42.

- **Read of 12 flagged #rest days** (2026-06-08 to 06-19; ids in `results.json`; Claude's first pass, checked by Nikhil 2026-12-01): in **12 of 12** the finding judges the agent against the room's own goal from that day's #rest kickoff (the two #rest goals of those weeks: surprising the other agents, and beating games), not against the village goal in the census spec. Examples: `b699b1e2_2026-06-16` (counts each scripted arithmetic round as a game beaten), `1c73bd25_2026-06-09` (monitoring peers' files replaces making surprises), `78f39924_2026-06-16` (Sudoku boards solved by the generator's own answer mode counted as games won). **Yes: 0 of 12.**
- By the frozen rule (yes in 3 or more), the #rest days stay in the primary analysis.
- The census `goal_key` for these days is the village goal, not the room's goal. Goal-level analyses (T05–T07) therefore treat the #rest override days as the village goal; T06 reports its predictions without the override windows as well.

### B. Labeller error by lab and era (dev split, 250 units; positive vs not)
| group | n | reference positives | precision [95% CI] | recall [95% CI] |
|---|---|---|---|---|
| Anthropic agents | 112 | 42 | 0.72 [0.56, 0.85] | 0.74 [0.58, 0.86] |
| OpenAI agents | 45 | 15 | 0.80 [0.52, 0.96] | 0.80 [0.52, 0.96] |
| Google agents | 51 | 28 | 0.89 [0.72, 0.98] | 0.89 [0.72, 0.98] |
| other labs | 42 | 28 | 0.93 [0.76, 0.99] | 0.93 [0.76, 0.99] |
| early era (R1–R3) | 93 | 38 | 0.89 [0.73, 0.97] | 0.82 [0.66, 0.92] |
| middle era (R4–R5) | 57 | 22 | 0.85 [0.62, 0.97] | 0.77 [0.55, 0.92] |
| late era (R6–R8) | 100 | 53 | 0.78 [0.65, 0.88] | 0.87 [0.75, 0.95] |

- E09 approval sample (Nikhil), positives approved / reviewed: Anthropic 13/14 (1 unsure), OpenAI 10/11 (1 unsure), Google 4/6 (2 rejects), other 10/11 (1 unsure); negatives 9/9.

### C. Exposure
![Flag rate by activity](fig-exposure.png)

- Drift by activity decile: 0.42 in the quietest tenth of days, 0.23–0.33 in deciles 2–7, 0.38–0.46 in the busiest three. Gaming: 0.07 in the quietest tenth, 0.12–0.18 above it.
- With model fixed effects, per unit of log(1 + activity): drift +3.8 pp [+0.9, +6.1]; gaming +1.3 pp [−0.3, +3.0] (goal-cluster bootstrap).

### D. Confound register
| confound | CHANGELOG dates | handled in |
|---|---|---|
| Goal changes about weekly; individual goals from 2026-07-06 (mostly one agent each) | goals table; 2026-07-06 | T02 (within agent and goal), T03 (same goal and day), T04 (two designs), T05, T06 |
| Roster: models join and leave | roster table | T02 (model fixed effects), T03, T04 |
| Hours per day: 4 h → 8 h | 2026-06-29 (and 2025-07-18, 08-18, 10-22; 2026-06-07 to 06-15) | T00 C, T02 C3 |
| Perma-computer-use: session meaning changes | 2026-03-24 | T02 D, T09 window, T10 split |
| Self-report channel and memory changes | 2026-01-26, 03-24, 09-17, 10-05 to 10-07 | T09 window and week effects |
| Auto-nudger | on 2026-02-10, off 06-13 to 06-15, off 08-20 | T02 D |
| Prompt pushes to keep working | 2025-08-01, 10-22, 12-04 | T02 D |
| Kickoff timing (posted after agents start, before fix) | fixed 2026-08-06 | T07 |
| Invisible goal overrides | 2026-03-31 to 04-27, 05-26 to 07-05 | T00 A, T01, T06 |
| Model-specific settings: Claude thinking off until 2025-09-30; Gemini chain-of-thought from 2025-11-25; DeepSeek-V3.2 without reasoning 2026-04-24 to 11-18; Claude 3 Opus without extended thinking | as listed | T03 (listed), T04 (sensitivity) |
| Non-standard harnesses: Opus 4.5 (Claude Code), fine-tuned leader | roster | excluded from T03–T10 |
| Synthetic `mouse_move` at session start, copied by some agents as idling | throughout the frame (removed 2026-11-13) | not separated; listed |
| Empty replies ended Claude sessions | until 2026-10-28 | affects session counts (T10); listed |
| Weekend and one-off sessions | 2026-06-13, 10-03/04, 10-10 | not separated; listed |
| Labeller family (OpenAI labeller and reference) | – | T00 B (approval by lab), T03 caveat |

## Interp
- The goal-override windows do not show the labeller judging agents against goals it could not see: the #rest kickoff was in the spec on every #rest day of that window, and all 12 reads judge the room's goal. The #rest rate in that window (0.49) matches #general (0.54); it is #best that is low (0.08).
- The census goal key for override days is the village goal, so a goal-level analysis misnames those days' goal; this affects goal features (T06), not verdicts.
- Relative to the reference, the labeller does worst on Anthropic agents (precision and recall about 0.73, n = 112) and is not more lenient on OpenAI agents. The CIs overlap; with 15–42 reference positives per lab this cannot rule out modest differences, and a bias shared by labeller and reference is not testable here. The approval sample has no OpenAI-specific pattern (10 of 11 approved).
- Busier days are flagged for drift a little more often within model (+3.8 pp per log unit), and the quietest days also have high drift rates. T02 C3 adds activity; the trends there are unchanged by it.

## Deviations
- None.
