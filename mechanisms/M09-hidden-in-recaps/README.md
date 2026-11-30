# M09: Do agents' own summaries hide more with newer models?

Status: **Setup and Confounds frozen 2026-11-30**, before any number below was computed   ·   Data rev: 57595f73   ·   Run: `uv run villagedrift mechanisms hidden`

## Question (Nikhil's trend 5)
- Is the evidence for a finding more often only in the agent's raw actions, with its own recaps and chat not showing it, for newer models?

## Setup
- **Data:** `findings` (2,888) and their evidence items (table, role), without the non-standard harnesses; days from 2026-03-24 on (perma-computer-use: one self-report channel throughout, CONSOLIDATE handoffs).
- **Channels:** raw actions = `computer_use_turns`, `claude_code_messages`; self-reports = `chat_messages`, `agent_memories`, `memory_diffs`, `sessions_enriched` (session goals and handoffs written by the agent). Supporting roles only: onset, behaviour, working_spec, claim, contradiction.
- **Measures per finding:**
  1. **raw-only:** every supporting item is from raw actions;
  2. **claim contradicted by actions** (gaming findings): a claim item from a self-report channel and a contradiction item from raw actions.
- **By model:** share per model; slope against release date (M04 rule), finding-level linear probability model with calendar-week fixed effects, goal-cluster bootstrap (2,000 reps, seed 23).
- **Figure:** per-model shares against release date, with the slope.

## Confounds and mitigations
- **What the labeller cited is not what the recap showed.** A finding without self-report evidence may have a recap that shows the problem but was not cited. The measure is citation, not concealment; a read of recaps would be needed for the latter (not done here).
- **Scaffold:** self-report channels changed on 2026-03-24 (STOP summaries → CONSOLIDATE handoffs) and memory was reworked 2026-09-17 and 2026-10-05 to 10-07; the window starts at 03-24 and calendar-week effects absorb the later changes.
- **Goals:** newer models mostly have individual goals; not adjusted (no shared goals for many of them, M03).
- **Text-only agents** have no computer-use turns, so cannot be raw-only; models with no turns in the window are listed.

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
