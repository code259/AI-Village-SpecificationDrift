# M06: Which kinds of goal produce drift, and which produce gaming?

Status: **Setup, Confounds and codebook frozen 2026-11-30**, before any goal was labelled   ·   Data rev: 57595f73   ·   Run: `uv run villagedrift mechanisms goal-features`

## Question (Nikhil's trend 2)
- Does gaming cluster on goals whose success the agents count themselves, and drift on open-ended goals?

## Setup
- **Goal labels:** all 87 goal keys coded on four features by the frozen codebook (`codebook.md`, schema `labels.schema.json`): `metric_source` (external / self_reported / none), `interaction` (competitive / collaborative / independent), `concreteness` (concrete / open_ended), `needs_outside_humans` (yes / no).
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

## Interp

## Deviations
