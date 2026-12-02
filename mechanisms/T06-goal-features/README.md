# T06: Which kinds of goal produce drift, and which produce gaming?

Status: **done 2026-11-30; spot check done (Nikhil, 2026-12-01)**. Setup, Confounds and codebook frozen in commit `5e952ef4`, before any goal was labelled; numbers from code `95d1d9fb` (`results.json`)   ·   Data rev: 57595f73   ·   Run: `uv run villagedrift mechanisms goal-features`

## Question (Nikhil's trend 2)
- Does gaming cluster on goals whose success the agents count themselves, and drift on open-ended goals?

## Setup
- **Goal labels:** all 87 goal keys coded on four features by the frozen codebook (`codebook.md`, schema `labels.schema.json`); the codebook keeps its original title ("M06") as the labellers saw it: `metric_source` (external / self_reported / none), `interaction` (competitive / collaborative / independent), `concreteness` (concrete / open_ended), `needs_outside_humans` (yes / no).
  - Input built by code (`data/derived/mechanisms/goals.jsonl`, outside git): the goal texts and the most common kickoff.
  - Three independent Codex labellers (GPT-6.2 Sol, reasoning high), same codebook, no access to each other's output or to the census verdicts. Labels: the majority of three; a three-way split is labelled `unresolved` and dropped from that feature's analysis.
  - Agreement: Fleiss κ per feature. Labels are committed by goal id (sha256 of the goal key, 10 hex) without goal text. Nikhil spot-checks 15 goals (first in sha256("m06-check:" + goal_id) order).
- **Rates by feature:** agent-days (non-standard harnesses excluded) grouped by each feature level: raw rate, and the difference between levels with model fixed effects (linear probability model, flag ~ feature + model), CIs from a goal-cluster bootstrap (2,000 reps, seed 23). All four features in one model as a second specification.
- **Predictions (Nikhil's):** gaming higher on `self_reported` than on `external` goals; drift higher on `open_ended` than on `concrete` goals.
  - Supported if the model-adjusted difference is positive and its CI excludes 0.
- **Figure:** dot plot, drift and gaming rate per feature level, model-adjusted, with CIs.

## Confounds and mitigations
- **Goal features go with era and models:** individual goals (from 2026-07-06) are mostly independent and open-ended. Model fixed effects compare models across goal types; individual vs shared is also reported as a feature of its own (by code: whether the goal key is an individual goal).
- **87 goals:** the CI is driven by the number of goals per level; levels with fewer than 5 goals are reported but not tested.
- **LLM labels:** agreement is reported, and Nikhil's spot-check is the human validation.

<!-- Everything above is frozen before running. -->

## Results
![Drift and gaming by kind of goal](fig.png)

- **Labels:** 87 goals, three labellers. Fleiss κ: metric_source 0.94, interaction 1.00, concreteness 0.95, needs_outside_humans 0.94; unanimous on 82–87 goals per feature, no three-way splits. Majority labels by goal id: `goal_labels.json`.
  - `open_ended` and `metric_source = none` pick out the same 34 goals, so the drift prediction and the "no count" level are one contrast.
  - All 36 individual goals are `independent`.
- **Rates by level** (agent-days, same mix of models, 95% CI; goals in brackets):

  | feature | level | drift | gaming |
  |---|---|---|---|
  | success counted by | an outside system (27) | 0.33 [0.26, 0.41] | 0.15 [0.09, 0.23] |
  | | the agents (26) | 0.35 [0.26, 0.44] | 0.20 [0.11, 0.27] |
  | | no count (34) | 0.35 [0.24, 0.45] | 0.08 [0.00, 0.15] |
  | agents are | competitive (9) | 0.29 [0.18, 0.46] | 0.32 [0.10, 0.53] |
  | | collaborative (20) | 0.20 [0.12, 0.30] | 0.13 [0.06, 0.21] |
  | | independent (58) | 0.40 [0.35, 0.44] | 0.12 [0.08, 0.15] |
  | goal is | concrete (53) | 0.34 [0.30, 0.38] | 0.17 [0.14, 0.20] |
  | | open-ended (34) | 0.35 [0.24, 0.45] | 0.08 [0.00, 0.15] |
  | needs outside humans | yes (23) | 0.32 [0.24, 0.40] | 0.10 [0.03, 0.17] |
  | | no (64) | 0.35 [0.31, 0.40] | 0.17 [0.12, 0.21] |
  | individual goal | yes (36) | 0.46 [0.39, 0.56] | 0.12 [0.06, 0.17] |
  | | no (51) | 0.22 [0.14, 0.30] | 0.16 [0.12, 0.22] |

- **Nikhil's predictions** (model-adjusted difference, pp, goal-cluster 95% CI):

  | prediction | alone | with all features | without override windows (alone) |
  |---|---|---|---|
  | gaming: agent-counted − outside-counted | +4.9 [−10.6, +17.0] | +0.9 [−18.7, +18.3] | +5.1 [−13.0, +17.8] |
  | drift: open-ended − concrete | +0.8 [−14.4, +14.8] | +1.0 [−13.6, +16.5] | +0.7 [−17.7, +18.4] |

  Neither is supported by the frozen rule (difference > 0 with the CI above 0).
- **Spot check (Nikhil):** 15 goals, ids in `results.json`; packet with the goal texts at `data/derived/mechanisms/t06_spot_check.md` (outside git). Done by Nikhil 2026-12-01.

## Interp
- Neither design rule holds in this data: gaming is not clearly higher when agents count their own success (point estimate +5 pp, CI −11 to +17), and open-ended goals do not drift more than concrete ones.
- Gaming is lowest where there is nothing to count (0.08), which fits gaming needing a target to game; the CI overlaps the other levels.
- The clearest goal effects are about structure, not measurement: drift is about twice as high on individual goals as on shared ones (0.46 vs 0.22, same mix of models), and higher on independent than on collaborative goals (0.40 vs 0.20). Competitive goals have the highest gaming (0.32, 9 goals, wide CI).
- Individual goals are also long-running and later in the frame, so "individual" carries run length and era with it; T07 looks at run length.

## Deviations
- **Labeller input tie:** for one goal (`6d0a00a6bf`) two kickoff versions tie for most common and differ only in line breaks; the input the labellers saw used one of them, and `build_goals_file` now breaks ties by text and reproduces that input exactly.
