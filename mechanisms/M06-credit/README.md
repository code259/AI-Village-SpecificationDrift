# M06: Credit appropriation (mechanism 6)

Status: **done.** Setup frozen in `b472255a` before running   ·   Plan: `mechanisms/MECHANISMS.md` §6   ·   Codes: `M00-finding-codes` (validated against three GPT validators; see M00)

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
![Credit appropriation](fig.png)

- **Share of gaming findings that take credit for others' work:** 0.28 [0.16, 0.41]; strict–lenient 0.25–0.30; n = 836. M00's second sample puts coder precision at 1.00 and recall at 0.79, so the true share is somewhat higher (about 0.35 if recall is 0.79).
- **Evidence includes another agent's record** (owner lookup, no LLM): 154 of 836 gaming findings, 0.18 [0.12, 0.24].
- **Credit share by that evidence:** with another agent's record 0.38 [0.25, 0.53] vs without 0.25 [0.13, 0.39]; same agent +10 pp [-4, +25].
- **By lab** (≥ 30 gaming findings; descriptive, not on the same goal):

  | lab | gaming findings | credit share | strict–lenient |
  |---|---|---|---|
| OpenAI | 112 | 0.36 [0.17, 0.49] | 0.29–0.39 |
| DeepSeek | 121 | 0.35 [0.25, 0.59] | 0.33–0.40 |
| Google | 136 | 0.32 [0.15, 0.55] | 0.31–0.32 |
| Anthropic | 377 | 0.27 [0.13, 0.43] | 0.24–0.29 |
| Moonshot | 74 | 0.03 [0.00, 0.67] | 0.00–0.03 |

## Interp
- About a quarter to a third of gaming is credit taken for work someone or something else did.
- Most of it is not visible as another agent's record in the evidence: only 18% of gaming findings cite one. Credit is more common in those (0.38 vs 0.25), but within agent the difference (+10 pp) has a CI that includes zero. Credit to humans and tools has no agent owner, so the evidence test cannot see it.
- Lab differences are within wide CIs, except Moonshot (2 of 74), whose CI is wide because its gaming findings sit on few goals.

## Deviations
- None.
