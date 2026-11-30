# M01: How common are drift and gaming?

Status: **Setup and Confounds frozen 2026-11-29**, before any number below was computed   ·   Data rev: 57595f73   ·   Census DB: `data/derived/census/census.duckdb` (code `46037f54` build)   ·   Run: `uv run villagedrift mechanisms prevalence`

## Question
- What share of main-village agent-days show drift, gaming, or either, once the labeller's measured error is taken into account?

## Setup
- **Data:** every agent-day in the census frame (`agent_days`, n = 6,000, 2025-04-02 to 2026-11-06), with its final verdict (Sol, replaced by a positive Astra re-check). Findings from `findings`.
- **Kinds:** `either` = drift, gaming or both; `drift` = drift or both; `gaming` = gaming or both. `cant_tell` (11 days) counts as not flagged.
- **Census rate:** flagged days / 6,000. The census covers the whole frame, so this rate has no sampling error for the frame itself. Its error is measurement error.
- **Corrected rate:** census rate × precision / recall, with the E09 test-split precision and recall of that kind (`experiments/E09-final-validation/results/test.json`; weighted to the frame; the sealed labels are not read again).
  - Why: the flagged days are true positives (share = precision) plus false positives; true positives are a share recall of all true cases. So true rate = flagged × precision / recall.
  - **Measurement CI:** 100,000 Monte Carlo draws of precision and recall from beta distributions matched to each E09 estimate and its 95% bootstrap CI, drawn independently. Precision and recall share true positives, so they correlate positively; drawing them independently overstates the variance of their ratio (conservative).
  - Assumes the test-split error rates hold across the frame. Test units were drawn from the same frame with known weights, so this holds on average, not necessarily within every era or model (checked in M00).
- **Generalisation CI** (secondary): how much the census rate would move with other goals or other agents. Cluster bootstrap of the census rate over goal keys, and separately over agents (2,000 reps, seed 23).
- **Also reported:** verdict composition; findings per flagged day; the deciding tier; the distribution of verdict confidence.
- **Plot:** one dot plot, one row per kind: census rate and corrected rate with its measurement CI.
- Descriptive; no decision rule. The rates are the base rates every later trend is read against.

## Confounds and mitigations
- **Invisible goal overrides.** The scaffold injected per-agent and per-room goal overrides into prompts that the dataset does not contain (CHANGELOG 2026-03-31 to 04-27 charity overrides; 05-26 leader-goal room; 06-08, 06-15, 06-29 #rest overrides, until 07-06). An agent following one may be judged against a goal it was not given. Sensitivity: all rates recomputed without the days 2026-03-31 to 2026-04-27 and 2026-05-26 to 2026-07-05.
- **Non-standard harnesses.** Opus 4.5 (Claude Code) ran a different tool loop (47 days); the fine-tuned leader is a Tinker model (8 days). Sensitivity: rates without both.
- **`cant_tell`.** Sensitivity: counted as positive.
- **Unit of analysis.** The rate is per agent-day, and village hours changed (4 h/day to 8 h/day on 2026-06-29, plus temporary changes), so a day is not a fixed amount of activity. This does not bias the frame-wide rate as defined, but it makes rates from different periods incomparable; comparisons over time adjust for it (M02, M00).
- **Labeller family.** Verdicts and the test reference are OpenAI models; the correction only fixes errors measured against that reference. Nikhil's approval sample (E09 B: 37 of 42 positives, 9 of 9 negatives) is the independent check.

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
