# M05: Do self-handoffs carry drift forward?

Status: **Setup and Confounds frozen 2026-11-30**, before any number below was computed   ·   Data rev: 57595f73   ·   Plan: `mechanisms/MECHANISMS.md` #5   ·   Run: `uv run villagedrift mechanisms handoffs`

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

## Interp

## Deviations
