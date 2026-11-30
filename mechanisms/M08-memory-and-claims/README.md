# M08: Does writing drift to memory or announcing it in chat make it stick?

Status: **Setup and Confounds frozen 2026-11-30**, before any number below was computed   ·   Data rev: 57595f73   ·   Plan: `mechanisms/MECHANISMS.md` #8   ·   Run: `uv run villagedrift mechanisms memory`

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

## Interp

## Deviations
