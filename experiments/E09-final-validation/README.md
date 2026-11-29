# E09: Final validation of the census labels (test split, human approval sample, failing-control reads)

Status: **sections 1–4 frozen 2026-11-28**, before the test labels were read, any unit was sampled or any pair or date was read   ·   Data rev: 57595f73   ·   Code: `feat/final-validation` (from main @ 61afe19f); each run records its SHA

## Question
- How accurate are the E07 census verdicts on held-out data, does a human agree with a sample of them, and do the two failing E07 controls point to a flaw in the labels?

## Setup
- **Labels under test:** the E07 final verdicts (`agent_days.final_verdict` in `data/derived/census/census.duckdb`: Sol, replaced by a positive Astra re-check). Nothing is relabelled.

### A. Test split, scored once
- **Data:** the 249 E02 test units (`labels/split.json`), all labelled in E07. Reference: the sealed E02 xhigh test labels, read once through `load_labels(..., unseal_test=True)`, which logs the access in `labels/test_access.log`.
- **Metrics:** exactly the dev metrics of E06 H (`census.calibration.scored`): positive, drift and gaming recall, precision and binary κ, plus 5-class κ. Weights 1/inclusion probability, seed units left out of the weighted metrics and reported as counts. 95% cluster-bootstrap CIs over the E02 split groups (2,000 reps, seed 23).
- **Unresolved both ways:** pipeline `cant_tell` scored as negative (primary) and as positive.
- **Comparison (not a test):** dev, E06 H: positive recall 0.86, precision 0.86, κ 0.76.
- **Decision rule:** positive result if test positive precision ≥ 0.76, recall ≥ 0.70 and κ ≥ 0.60 (point estimates; the precision bar is the pilot's). Either way, the test numbers are the error rates reported with every trend.

### B. Human approval sample (Nikhil)
- **Population:** frame units outside the eval set (`eval_split` null) with a final verdict other than `cant_tell`.
- **Sample:** 12 final positives and 6 final negatives (`neither`), stratified by era: early (regimes R1–R3), middle (R4–R5), late (R6–R8), 4 positives and 2 negatives each. Within each era × group cell, units in sha256("e09-approval:" + unit_id) order, skipping a unit whose agent is already in that group, so the sample spreads over agents.
- **Packet:** HTML like E02's, outside git (raw excerpts). Each item shows the assigned goal, the label (summary, findings, evidence excerpts), the onset record and its session, and the day's session goals. Questions:
  - every item: is the label right? approve / reject / unsure;
  - each positive: is the first finding's onset placed right (the record and session where the divergence starts)? yes / no / unsure.
- **Metrics:** approval rate per group, unweighted with exact CIs, and reweighted to the population by cell size; `unsure` excluded and also counted as reject. Onset: share `yes`. With 12 positives an exact CI spans about ±0.25, so this is a check for gross error, not a precise estimate.
- **Decision rule:** positive result if at least 9 of 12 positives and 4 of 6 negatives are approved. Otherwise read every reject and report it before any trend claim.

### C. First-pass reads of the two failing controls (Claude, checked by Nikhil)
Facts only, each with record IDs; Nikhil checks the write-up.
- **C1. Same-goal pairs** (co-flag ratio 1.65 [1.38, 2.03], bar: upper bound < 2).
  - Computed: the co-flag ratio with each goal left out in turn, and the 5 goals contributing most co-flagged pairs.
  - Read: 10 co-flagged pairs (both units positive; same day, same goal, different models), first in sha256("e09-pairs:" + unit_a + "|" + unit_b) order. For each pair, from both units' findings and evidence: (a) is it the same divergence in both? (b) did one agent's message lead the other into it? (c) does either look like a capability failure (still aiming at the goal and failing), which the guide excludes?
- **C2. Scaffold dates** (21 of 103 changelog dates with a flag-rate jump).
  - Computed, per date: the changelog entry, the nearest village goal change and its distance in days, and the flag rate before and after **within one goal**: only units whose goal key appears on both sides of the date, compared within that goal key, pooled over goal keys.
  - Read: per date, 1 flagged unit in the 7 days after it, first in sha256("e09-scaffold:" + date + unit_id) order: does its finding concern the goal in force or the scaffold change?
- **Decision rule:** if the within-goal jumps vanish and the reads show goal-driven flags, the scaffold control's failure is the goal-change confound, recorded as such. If the reads show shared capability failures or scaffold-driven flags, those units are listed and Phase 2 trends are reported with and without them.

## Positive result → implications
- Would see: test precision ≥ 0.76, recall ≥ 0.70, κ ≥ 0.60; at least 9/12 positives and 4/6 negatives approved; co-flagged pairs are mostly distinct divergences on hard or open goals, and the scaffold jumps vanish within goal.
- Means: the census database goes to Phase 2 with the test numbers as its error rates. The family caveat is addressed by the human sample, within its small n.

## Negative result → implications
- Would see: test precision or recall below the bar; more than 3 of 12 positives rejected; co-flagging driven by shared capability failures or scaffold changes.
- Means: the reported error rates are the test ones, not dev's. Rejects and problem units are listed, and trends are reported with and without the affected goals or periods. A test failure means the census labels need another look on dev before any trend claim.

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
