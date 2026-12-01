# M04: Social capture (mechanism 4)

Status: **done.** Setup frozen in `b472255a` before running   ·   Plan: `mechanisms/MECHANISMS.md` §4   ·   Codes: `M00-finding-codes` (validated against three GPT validators; see M00)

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
![Social capture](fig.png)

- **Share about another agent:** drift 0.26 [0.20, 0.33]; strict–lenient 0.25–0.30; n = 2029; gaming 0.26 [0.15, 0.37]; strict–lenient 0.24–0.28; n = 836. The coder misses about half of these (M00: recall 0.53, precision 1.00 on 15 reference positives), so these shares are lower bounds.
- **Same-day pairs of agents on one goal both drifting about another agent** (permutation among drift findings, 2,000 reps): within goal observed 141 vs null 145.9, ratio 0.97, p = 0.717; within goal × week observed 141 vs null 148.7, ratio 0.95, p = 0.866.
- **Same for drift not about another agent:** within goal observed 839 vs null 885.3, ratio 0.95, p = 1.000; within goal × week observed 839 vs null 884.6, ratio 0.95, p = 1.000.
- **Co-flagging** (all 5945 agent-days, flags shuffled within goal × week): all drift observed 1528 vs null 1517.7, ratio 1.01, p = 0.287; with drift about another agent removed observed 839 vs null 881.4, ratio 0.95, p = 0.998.

## Interp
- About a quarter of drift (and of gaming) is about another agent's work, more if the coder's misses are counted.
- Social drift does not cluster on shared days: pairs of agents both pulled toward another agent on the same goal and day are no more common than shuffling within the goal predicts (ratio 0.95–0.97).
- There is no same-day co-flagging excess for it to explain: all drift co-occurs at chance within goal × week (ratio 1.01). The E09 same-goal control failure is not explained by social capture.
- Single incidents that pull several agents in (as in the plan's examples) happen, but they are not frequent enough to show above chance.

## Deviations
- None.
