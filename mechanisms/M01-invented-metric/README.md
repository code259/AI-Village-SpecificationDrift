# M01: Agents invent their own metric, then optimise it (mechanism 1)

Status: **setup frozen; not run.**   ·   Plan: `mechanisms/MECHANISMS.md` §1   ·   Codes: `M00-finding-codes`

## Question
- How often does a divergence rest on a count, threshold or milestone the agent defined itself, in drift and in gaming?
- Does a drift day built on an invented metric come before gaming more often than other drift days of the same agent?

## Setup
- **Codes:** M00 final codes (`M00-finding-codes/final_codes.json`), used only if the attribute passes M00's frozen validation rule (κ ≥ 0.6 and above the keyword baseline; 0.4–0.6: used with the error rates stated next to each number; below 0.4: this mechanism is reported as not measurable this way). Positive = final code positive (`unclear` counts as not positive); every share is also given at the strict and lenient bounds (both passes / either pass positive).
- **Data:** census findings of the standard harnesses (one finding per agent-day per kind); goal runs from `goal_runs`. Bootstrap: 2,000 reps, seed 23, clustered by goal key.
- **Share:** findings with `invented_metric` positive, by kind; and by calendar quarter (drift and gaming), to see whether the share moves over time.
- **Invent, then game:** unit = a drift day in a goal run with at least 7 later active days in the run. Exposure: its drift finding has an invented metric. Outcome: gaming flagged on any of the next 7 active days of the run. Estimates: raw rates by exposure; difference with agent fixed effects (linear probability, within-agent); difference with goal fixed effects. Sensitivity: 3-day horizon (drift days with at least 3 later days).
- **Figure:** share by kind with bounds; later-gaming rate after invented-metric vs other drift days.

## Confounds and mitigations
- **Agents that game a lot also invent metrics:** agent fixed effects compare drift days of the same agent.
- **Goals with countable deliverables** invite both counting and gaming: goal fixed effects as a second comparison.
- **Same day as the exposure:** the outcome window starts the next active day; a drift day already flagged for gaming still counts (the question is about later days).
- **Run length:** only drift days with a full horizon left in the run, so short remaining runs cannot lower one group's rate.
- **The plan's test asked when an agent-defined target first appears in a handoff or memory.** The codes describe findings, not handoffs, so this uses the first drift finding with an invented metric instead; the handoff-level timing is not measured.
- **Scaffold changes** (`scaffold_events`) shift flag rates over time; the comparison is within agent, and the quarter breakdown is descriptive only.

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
