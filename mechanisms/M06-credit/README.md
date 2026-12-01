# M06: Credit appropriation (mechanism 6)

Status: **setup frozen; not run.**   ·   Plan: `mechanisms/MECHANISMS.md` §6   ·   Codes: `M00-finding-codes`

## Question
- What share of gaming findings count, claim or present as the agent's own work something another agent, a human or a tool did?
- How often does gaming evidence include another agent's record, and does credit-taking go with it?

## Setup
- **Codes:** M00 final codes (`M00-finding-codes/final_codes.json`), used only if the attribute passes M00's frozen validation rule (κ ≥ 0.6 and above the keyword baseline; 0.4–0.6: used with the error rates stated next to each number; below 0.4: this mechanism is reported as not measurable this way). Positive = final code positive (`unclear` counts as not positive); every share is also given at the strict and lenient bounds (both passes / either pass positive).
- **Data:** census findings of the standard harnesses (one finding per agent-day per kind); goal runs from `goal_runs`. Bootstrap: 2,000 reps, seed 23, clustered by goal key.
- **Share:** gaming findings with `credit_others` positive, with bounds.
- **Evidence speakers (code only, no LLM):** for each gaming finding, whether any evidence record is owned by another village agent (record owner lookup, as the M00 coder input). Share of gaming findings with such evidence; credit share with vs without it (raw difference; and with agent fixed effects).
- **By lab:** credit share among gaming findings per lab (descriptive; labs with ≥ 30 gaming findings), with bootstrap CIs.
- **Figure:** credit share with bounds; credit share by whether the evidence includes another agent's record; by lab.

## Confounds and mitigations
- **The labeller decides what evidence to cite:** another agent's record in the evidence shows the labeller looked at it, not that the agent saw it.
- **Credit to tools and humans** has no record owner among agents, so the evidence test covers only credit taken from agents; the code covers all three.
- **Labs differ in goals and periods:** the lab breakdown is descriptive and not compared on the same goal (too few gaming findings per goal).
- **Scaffold changes:** sub-agent tools (Claude Code sessions) make tool-made work more common in later periods; reported as a note, not tested.

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
