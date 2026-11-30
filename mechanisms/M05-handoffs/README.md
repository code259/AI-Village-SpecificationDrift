# M05: Do self-handoffs carry drift forward?

Status: **done 2026-11-30**. Setup and Confounds frozen in commit `6b4f1daa`, before any number below was computed; numbers from code `37bcfde6` (`results.json`)   ·   Data rev: 57595f73   ·   Plan: `mechanisms/MECHANISMS.md` #5   ·   Run: `uv run villagedrift mechanisms handoffs`

## Question
- Does drift start in the agent's own handoffs and notes rather than mid-action, did making the handoff the next session's goal (2026-03-24) change that, and do working specs settle on a stable form as drift continues?

## Setup
- **Data:** `findings`, `goal_runs`, `agent_days`, without the non-standard harnesses. The first finding of each kind in each goal run is the run's onset.
- **A. Where onset is recorded.** The onset record's table, grouped: handoff or note (`sessions_enriched`: session goals and handoffs; `memory_diffs`, `agent_memories`), action (`computer_use_turns`, `computer_use_sessions`, `claude_code_messages`), chat (`chat_messages`), other (`events`). Shares by kind and by period (before / from 2026-03-24), exact 95% CIs.
- **B. 2026-03-24 as a natural experiment** (perma-computer-use: the CONSOLIDATE handoff becomes the next session's goal). Agents with days both in the 28 days before and the 28 days from that date:
  - drift and gaming rate after minus before, within agent (agent-day weighted), bootstrap over agents (2,000 reps, seed 23);
  - share of onsets recorded in a handoff or note, before vs after (all findings of those agents in the window).
- **C. Does the working spec settle?** Within a goal run, for consecutive drift days: token Jaccard similarity of the working spec with the previous drift day's spec, by position in the streak (2nd, 3rd, 4th, 5th+ day). Baseline: similarity with the spec of a random other agent's drift finding from the same calendar week (1 draw per pair, seed 23). Also the share of working specs with a number or a count word (`finding_codes.NUMBER`) by streak position.
- **Figures:** (1) where onsets are recorded, by kind and period; (2) spec similarity by streak position against the baseline.

## Confounds and mitigations
- **Where the labeller looked:** the onset record is what the labeller cited; handoffs are concise and quotable, which may draw citations. Reported as a limitation.
- **B is a before/after comparison:** other changes landed 2026-03-11 to 03-24 (search_history, consolidate tool, pause tool) and goals changed in the window; T02 D found a within-agent, within-goal drift rise at this date (+12 pp [+2, +25]). B adds the onset-location shift.
- **C:** similarity of the labeller's own wording of consecutive days partly measures the labeller's consistency (it sees prior days); the cross-agent baseline controls for shared vocabulary, not for that.

<!-- Everything above is frozen before running. -->

## Results
![Where onsets are recorded](fig.png)

- **A. Onset record of each goal run's first finding** (share, runs in brackets):

  | kind, period | handoff or note | action | chat | other |
  |---|---|---|---|---|
  | drift, before 2026-03-24 (130) | 47% | 18% | 33% | 2% |
  | drift, from 2026-03-24 (144) | 44% | 45% | 7% | 3% |
  | gaming, before (114) | 24% | 42% | 34% | 0% |
  | gaming, from (82) | 20% | 66% | 13% | 1% |

- **B. 2026-03-24, same agents 28 days each side** (12 agents; agent-day weighted, bootstrap over agents):
  - drift rate change −6.9 pp [−11.3, −2.1]; gaming −14.3 pp [−19.7, −8.3];
  - share of those agents' onsets recorded in a handoff or note: 0.39 [0.18, 0.58] before, 0.33 [0.00, 0.75] after.
- **C. Working specs over a drift streak:**

  ![Spec settling](fig-specs.png)

  | streak day | 2 | 3 | 4 | 5+ |
  |---|---|---|---|---|
  | overlap with own previous day's spec | 0.10 | 0.11 | 0.12 | 0.15 |
  | overlap with another agent's spec, same week | 0.03 | 0.02 | 0.02 | 0.01 |
  | pairs | 280 | 189 | 137 | 895 |

  - Specs with a number or count word: 0.28 on streak day 1 (528 specs), 0.23–0.30 on days 2–4, 0.38 on days 5+.

## Interp
- Drift is most often first recorded in the agent's own handoffs and notes (44–47% of runs' first drift findings in both periods); gaming in its actions (42–66%). Before 2026-03-24 chat carried a third of first records; after it, actions took that share.
- The switch to handoffs as the next session's goal did not raise the share of onsets recorded in handoffs (0.39 → 0.33, wide CI), and the 12 agents active on both sides were flagged less in the 28 days after (drift −7 pp, gaming −14 pp). T02 D found +12 pp drift within agent and goal over 10 days at the same date; the two windows and comparisons differ (here goals change within the window), so the date's effect is not settled.
- Within a streak, the drifted spec stays similar to the previous day's and becomes more similar the longer the streak (0.10 → 0.15 overlap, against 0.01–0.03 for another agent's spec), consistent with the spec being carried forward; the labeller sees prior days, so part of this is its own wording.
- Quantified specs do not rise steadily over a streak (0.28 at day 1, 0.38 at 5+ with a wide CI); counts are not an attractor that specs converge to over days.

## Deviations
- None.
