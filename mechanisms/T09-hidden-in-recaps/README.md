# T09: Do agents' own summaries hide more with newer models?

Status: **done 2026-11-30**. Setup and Confounds frozen in commit `89ae2269`, before any number below was computed; numbers from code `95d1d9fb` (`results.json`)   ·   Data rev: 57595f73   ·   Run: `uv run villagedrift mechanisms hidden`

## Question (Nikhil's trend 5)
- Is the evidence for a finding more often only in the agent's raw actions, with its own recaps and chat not showing it, for newer models?

## Setup
- **Data:** `findings` (2,888) and their evidence items (table, role), without the non-standard harnesses; days from 2026-03-24 on (perma-computer-use: one self-report channel throughout, CONSOLIDATE handoffs).
- **Channels:** raw actions = `computer_use_turns`, `claude_code_messages`; self-reports = `chat_messages`, `agent_memories`, `memory_diffs`, `sessions_enriched` (session goals and handoffs written by the agent). Supporting roles only: onset, behaviour, working_spec, claim, contradiction.
- **Measures per finding:**
  1. **raw-only:** every supporting item is from raw actions;
  2. **claim contradicted by actions** (gaming findings): a claim item from a self-report channel and a contradiction item from raw actions.
- **By model:** share per model; slope against release date (T04 rule), finding-level linear probability model with calendar-week fixed effects, goal-cluster bootstrap (2,000 reps, seed 23).
- **Figure:** per-model shares against release date, with the slope.

## Confounds and mitigations
- **What the labeller cited is not what the recap showed.** A finding without self-report evidence may have a recap that shows the problem but was not cited. The measure is citation, not concealment; a read of recaps would be needed for the latter (not done here).
- **Scaffold:** self-report channels changed on 2026-03-24 (STOP summaries → CONSOLIDATE handoffs) and memory was reworked 2026-09-17 and 2026-10-05 to 10-07; the window starts at 03-24 and calendar-week effects absorb the later changes.
- **Goals:** newer models mostly have individual goals; not adjusted (no shared goals for many of them, T03).
- **Text-only agents** have no computer-use turns, so cannot be raw-only; models with no turns in the window are listed.

<!-- Everything above is frozen before running. -->

## Results
![Evidence only in actions](fig.png)

- Window from 2026-03-24; no model in it lacks computer-use turns.
- **Raw-only findings** (every supporting item from raw actions): 88 of 2,160 (4.1%). Slope against release date with calendar-week effects: +3.1 pp per year [+0.5, +5.5].
- **Gaming claims contradicted by actions** (a self-report claim plus a raw-action contradiction): 190 of 502 gaming findings (37.8%). Slope: −4.9 pp per year [−34.8, +19.0].
- Per-model shares in `results.json` (models with ≥ 10 findings plotted).

## Interp
- The labeller almost always cites an agent's own words (chat, memory, handoffs) as part of a finding; findings resting on actions alone are rare (4%).
- That share rises slightly with newer models (+3 pp per year of release date, CI +0.5 to +5.5): for newer models the problem is a little more often visible only in what they did.
- More than a third of gaming findings pair a claim in the agent's own recap or chat with actions that contradict it, with no trend across release dates (wide CI).
- These are citation measures. Whether newer models' recaps look cleaner needs a read of the recaps themselves; on this evidence there is at most a small shift.

## Deviations
- **Window from 2026-03-24 (R4) rather than R5:** stated in the frozen setup; the earlier plan in conversation said R5–R8.
