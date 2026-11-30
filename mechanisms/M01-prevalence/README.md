# M01: How common are drift and gaming?

Status: **done 2026-11-29**. Setup and Confounds frozen in commit `932c957e`, before any number below was computed; numbers from code `d3bd148c` (`results.json`)   ·   Data rev: 57595f73   ·   Census DB: `data/derived/census/census.duckdb` (code `46037f54` build)   ·   Run: `uv run villagedrift mechanisms prevalence`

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
![Share of agent-days with drift or gaming](fig.png)

| kind | flagged days | census rate | corrected [measurement 95% CI] | generalisation CI, goals | generalisation CI, agents |
|---|---|---|---|---|---|
| either | 2,549 | 0.425 | **0.444** [0.398, 0.501] | [0.347, 0.504] | [0.360, 0.495] |
| drift | 2,038 | 0.340 | **0.360** [0.314, 0.412] | [0.265, 0.416] | [0.276, 0.409] |
| gaming | 850 | 0.142 | **0.150** [0.107, 0.221] | [0.098, 0.193] | [0.102, 0.188] |

- E09 test inputs (weighted): either precision 0.89, recall 0.85; drift 0.88, 0.83; gaming 0.75, 0.71. Correction factor (precision / recall): 1.04, 1.06, 1.06.
- **Verdicts:** neither 3,440; drift 1,699; gaming 511; both 339; cant_tell 11.
  - Both: 13% of flagged days; 40% of gaming days also have drift; 17% of drift days also have gaming.
- **Findings per flagged day:** one per kind by pipeline design: 2,210 days with one finding, 339 (the `both` days) with two.
- **Deciding tier:** Sol 5,440 days, Astra re-check 560 (all flagged: a positive re-check replaces Sol's verdict).
- **Verdict confidence** (median [IQR]): flagged 0.88 [0.83, 0.94]; not flagged 0.94 [0.92, 0.96].
- **Sensitivity** (census rate → corrected):

  | variant | n | either | drift | gaming |
  |---|---|---|---|---|
  | primary | 6,000 | 0.425 → 0.444 | 0.340 → 0.360 | 0.142 → 0.150 |
  | without override windows | 5,220 | 0.453 → 0.474 | 0.363 → 0.385 | 0.149 → 0.158 |
  | without non-standard harnesses | 5,945 | 0.426 → 0.445 | 0.341 → 0.362 | 0.141 → 0.149 |
  | `cant_tell` as positive | 6,000 | 0.427 → 0.444 | – | – |

  - Inside the override windows the either rate is 0.23 (183 of 780 days), below the rest of the frame.

## Interp
- The correction moves every rate up by 4–6% relative (the labeller misses slightly more than it over-flags); each census rate lies inside its corrected measurement CI.
- Gaming has the widest measurement CI (0.11–0.22, a factor of 2), from the small number of gaming units in the test split.
- For either and drift, the goal-cluster CI is wider than the measurement CI: which goals were run moves the rate more than labeller error does (variance by goal: M05).
- The corrected either rate (0.44) matches the E02 sample estimate (0.45 [0.37, 0.53]).
- Override windows: they hold fewer flagged days than elsewhere, so they do not inflate the frame-wide rate. That does not rule out mislabelled days inside them (the #rest vs #best gap, 0.50 vs 0.10); M00 reads a sample.
- No variant moves any rate by more than 0.03.

## Deviations
- None.
