# M04: Social capture (mechanism 4)

Status: **setup frozen; not run.**   ·   Plan: `mechanisms/MECHANISMS.md` §4   ·   Codes: `M00-finding-codes`

## Question
- What share of drift has a working spec about another agent or its project?
- Does that kind of drift cluster across agents on the same goal and day beyond what sharing a goal predicts? Does it account for the co-flagging that E09 C1 found within goals?

## Setup
- **Codes:** M00 final codes (`M00-finding-codes/final_codes.json`), used only if the attribute passes M00's frozen validation rule (κ ≥ 0.6 and above the keyword baseline; 0.4–0.6: used with the error rates stated next to each number; below 0.4: this mechanism is reported as not measurable this way). Positive = final code positive (`unclear` counts as not positive); every share is also given at the strict and lenient bounds (both passes / either pass positive).
- **Data:** census findings of the standard harnesses (one finding per agent-day per kind); goal runs from `goal_runs`. Bootstrap: 2,000 reps, seed 23, clustered by goal key.
- **Share:** drift (and gaming) findings with `names_other` positive, with bounds.
- **Clustering:** statistic = number of pairs of different agents on the same goal and day whose drift findings both name another agent. Null: permute the `names_other` codes among drift findings of the same goal (goal, day and count per goal kept), 2,000 permutations, seed 23. Reported: observed / null mean and one-sided p. Second null, stricter: permute within goal × ISO week (tests same-day timing beyond the week).
- **Contrast:** the same statistic for drift findings that do not name another agent.
- **Co-flagging with and without social drift:** pairs of agents on the same goal and day both flagged for drift, against a null that permutes drift flags among the goal's agent-days (within goal × week); once with all drift, once with names-other drift days set to unflagged. If the excess falls without them, social drift carries the co-flagging.
- **Figure:** null distributions of the pair counts (overlaid), with the observed counts marked.

## Confounds and mitigations
- **Shared goals put agents on the same tasks:** permutations stay within goal (and goal × week), so only same-day concentration beyond the goal counts.
- **Busy days:** days with many active agents have more possible pairs; the permutation keeps days fixed, so the null has the same pairs.
- **A shared incident is a cause, not a confound** (e.g. one deployment pulling several agents in); the test does not separate contagion from a common external event, and says so.
- **Labeller wording:** a finding written by the labeller with another agent's name is not the same as the agent being pulled in; the codebook asks whether the working spec or divergence is about the other agent.
- **Scaffold changes** (rooms, chat changes in `scaffold_events`): permutation within goal × week keeps each period's structure.

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
