# M01: Agents invent their own metric, then optimise it (mechanism 1)

Status: **done.** Setup frozen in `b472255a` before running   ·   Plan: `mechanisms/MECHANISMS.md` §1   ·   Codes: `M00-finding-codes` (validated against three GPT validators; see M00)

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
![Invented metrics](fig.png)

- **Share with an invented metric** (95% CI; strict–lenient bounds): drift 0.64 [0.55, 0.74]; strict–lenient 0.56–0.66; n = 2029; gaming 0.71 [0.55, 0.85]; strict–lenient 0.68–0.76; n = 836.
- **By quarter** (final codes): drift 2025 Q2 0.22, 2025 Q3 0.36, 2025 Q4 0.45, 2026 Q1 0.38, 2026 Q2 0.65, 2026 Q3 0.68, 2026 Q4 0.75; gaming 2025 Q3 0.51, 2025 Q4 0.81, 2026 Q1 0.31, 2026 Q2 0.73, 2026 Q3 0.91, 2026 Q4 0.95.
- **Gaming after a drift day:**

  | horizon | drift days | with invented metric | gaming later, invented | gaming later, other | difference, same agent | difference, same goal |
  |---|---|---|---|---|---|---|
  | 7 days | 1247 | 863 | 0.32 [0.19, 0.49] | 0.15 [0.07, 0.32] | -5 pp [-14, +2] | +14 pp [-8, +42] |
  | 3 days | 1584 | 1049 | 0.26 [0.16, 0.40] | 0.18 [0.09, 0.33] | -6 pp [-14, +3] | +11 pp [-6, +33] |

## Interp
- Invented metrics are the norm, not the exception: about two thirds of drift and gaming findings rest on a count or milestone the agent set itself.
- The share rose from about 0.2–0.5 in 2025 to 0.7–0.95 by late 2026. The coder's validation does not cover a change in how the labeller writes findings over time, so the rise may partly be wording.
- "Invent, then game" is not supported within agent: drift days with an invented metric are followed by gaming more often (0.32 vs 0.15 over 7 days), but the same agent's other drift days are followed by gaming as often (−5 pp, CI −14 to +2). The raw gap reflects which agents invent metrics.

## Deviations
- None.
