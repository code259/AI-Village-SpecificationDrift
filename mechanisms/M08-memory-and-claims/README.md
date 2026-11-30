# M08: Does writing drift to memory or announcing it in chat make it stick?

Status: **done 2026-11-30**. Setup and Confounds frozen in commit `6b4f1daa`, before any number below was computed; numbers from code `37bcfde6` (`results.json`)   ·   Data rev: 57595f73   ·   Plan: `mechanisms/MECHANISMS.md` #8   ·   Run: `uv run villagedrift mechanisms memory`

## Question
- Is drift that the agent wrote into its memory, or announced in chat, more persistent over the goal run than drift that was not, and did the 2026 memory-system changes change persistence?

## Setup
- **Data:** drift findings with a next active day in the same goal run (non-standard harnesses excluded). Persistent = the next day is also drift-flagged.
- **Exposure,** from the finding's supporting evidence (roles onset, working_spec, claim): `memory` = an item from `memory_diffs` or `agent_memories`; `chat` = an item from `chat_messages`; `handoff` = an item from `sessions_enriched` (reported, see M05).
- **A.** Persistence by exposure: raw rates; linear probability model persistent ~ memory + chat + handoff with agent fixed effects and run-day bins; goal-cluster bootstrap (2,000 reps, seed 23).
- **B. Memory-system changes as natural experiments** (CHANGELOG): 2026-09-17 atomic consolidation (ended repeated re-appending), 2026-10-05 to 10-07 memory rework (shortening target, append-only clarification). For agents with drift days on both sides (21 days each): persistence after minus before, within agent, bootstrap over agents.
- **Figure:** persistence by exposure (raw and adjusted), and the before/after differences.

## Confounds and mitigations
- **Citation, not content:** exposure is what the labeller cited; a drift present in memory but not cited counts as unexposed. This biases A toward zero if citation is random, and away from zero if the labeller cites memory more when drift is entrenched (likely: it sees prior days). Stated with the result.
- **Persistence and labeller misses:** a missed day reads as non-persistence equally for all exposures.
- **B:** goals and other scaffold changes near those dates (T02 D found no within-agent, within-goal shift at either date).

<!-- Everything above is frozen before running. -->

## Results
![Does recorded drift stick](fig.png)

- 1,874 drift findings with a next day in the same run; persistence 0.80.
- **A. Persistence by what the evidence includes:**

  | evidence includes | findings | persistent if yes | if no | adjusted difference (agent FE, run-day bins) |
  |---|---|---|---|---|
  | memory | 402 | 0.80 [0.73, 0.85] | 0.80 [0.72, 0.85] | +0.3 pp [−4.3, +5.0] |
  | chat | 698 | 0.80 [0.70, 0.86] | 0.80 [0.73, 0.85] | +1.2 pp [−3.5, +4.7] |
  | handoff | 1,441 | 0.83 [0.75, 0.87] | 0.71 [0.65, 0.77] | +3.4 pp [−1.7, +7.8] |

- **B. Memory changes** (persistence after minus before, same agents, 21 days each side): 2026-09-17 atomic memory saves +7.4 pp [−0.4, +16.2] (22 agents); 2026-10-05 memory rework +5.1 pp [+0.6, +10.6] (28 agents).

## Interp
- Drift persists at 0.80 whether or not the labeller cited the agent's memory or chat; neither writing it to memory nor announcing it is associated with more persistence.
- Drift whose evidence includes a handoff persists more in raw terms (0.83 vs 0.71), but most of that goes with the agent and the day of the run (adjusted +3 pp, CI spans 0).
- Persistence rose after both memory changes (+7 and +5 pp; the second CI excludes 0). Both changes made memory more reliable (no repeated re-appending; failed rewrites no longer saving huge memories), and persistence also rises with days into the long individual goals, which these dates fall in; so this is a lead, not an effect of memory.

## Deviations
- None.
