# E05: Census labeller (fast OpenAI config, batch size, gate or no gate)

Status: running   ·   Date frozen: 2026-11-22   ·   Data rev: 57595f73   ·   Code: see `runs.jsonl` (branch feat/census-labeller)

## Question
- Can a fast OpenAI config, run as T3 subagents with the E02 procedure, label agent-days well enough to run on the remaining ~5,500 main-village agent-days overnight? Which config and batch size?
- Should GLiDE screen-v1 gate that census (forward 80%), or should the labeller read every agent-day?

## Setup
- **Data:** the 250 dev units (235 weighted by the E02 weights 1/π, 117 clusters; the 15 seed units reported apart). Test stays sealed. Reference labels: the E02 GPT-6.2 Astra xhigh labels (`load_labels(paths, "dev")`), never edited.
- **Procedure: E02's, unchanged except where noted.**
  - Brief `labels/prompts/census_brief_c1.md` = brief v2 with three changes: the model ID comes from the batch file, outputs go to `experiments/E05-census-labeller/units/<arm>/`, and the brief lists the files a labeller may read (no other label files, no `experiments/`).
  - Guide g2, schema `label-v1.json`, read-only `villagedrift bundle --max-tokens 0`, `record` and `query`, self-check with `villagedrift eval check --brief c1`. One label file per unit.
  - Verifier: `villagedrift eval verify`'s checks (schema, consistency, quotes and IDs against raw records). A failing file is quarantined and the unit retried once with its errors; a second failure makes the final label a code-written `cant_tell` (`fail_closed`), counted as not positive.
  - Integrity check per wave: `git status` shows changes only under `experiments/E05-census-labeller/units/`, and the derived Parquet sizes and mtimes are unchanged.
- **Arms** (Codex provider via T3 `delegate_task`, IDs from `orchestrator_capabilities` on 2026-11-22). Each run gets one batch file; batches have identical composition across arms (same seeded shuffle, round `r1`).

  | arm | model | `reasoningEffort` | batch size | runs |
  |---|---|---|---|---|
  | `terra-medium` | `gpt-6.1-terra` | medium | 5 | 50 |
  | `sol-low` | `gpt-6.2-sol` | low | 5 | 50 |
  | `sol-medium` (upper reference; dropped if usage gets tight) | `gpt-6.2-sol` | medium | 5 | 50 |
  | `<chosen>-b25` | the chosen arm's | the chosen arm's | 25 | 10 |

  - Runs are launched round-robin across the first three arms, with 15 running at a time (E02's main-pass parallelism), refilled as runs finish. The b25 run follows once the arm is chosen.
- **Timing.** `runs.jsonl` records each run's start (just before `delegate_task`). A run's duration is the latest mtime among its label files (first attempts included) minus its start. **Agent-minutes per unit** = Σ run durations, retry runs included / units labelled. **Projected wall clock** for 5,500 units = 5,500 × agent-minutes per unit / 15. "Overnight" = at most **10 h**. Reference: E02's xhigh pass, timed from `labelled_at` (its file mtimes were lost to checkout).
- **Metrics** (weighted, 235 non-seed units; 95% percentile cluster bootstrap over E02 split groups, which are unions of agent × spec_key, 2,000 reps; positive = drift, gaming or both):
  - recall and precision for positive, drift and gaming against the xhigh labels;
  - weighted Cohen's κ for positive (binary), drift, gaming and 5-class verdict. The ceiling is the xhigh-vs-xhigh relabel κ (positive 0.77 [0.62, 0.90]; unweighted, 60 units enriched for positives, so not a like-for-like ceiling);
  - first-attempt verifier failure rate and fail-closed rate;
  - agent-minutes per unit and projected wall clock;
  - seed units: verdict agreement count with the xhigh labels.
  - Paired comparisons (arm vs arm, gate vs no gate) use the paired cluster bootstrap on the same units.
- **Gate vs no gate** (from the same runs; no GLiDE re-run):
  - (a) the labeller on all units: predicted positive = labeller positive;
  - (b) screen-v1 at 80% forwarding, then the labeller: predicted positive = forwarded and labeller positive. Forwarding uses E04's out-of-fold decisions on the existing `F-final-s1` scores (E03 folds; reproduces recall 0.939 at 0.80). The 5% random negative forward is a measurement device and is left out;
  - recall cost = recall(a) − recall(b) for positive, drift and gaming; work saved = share of units not forwarded, and the hours that saves on the projection.
  - **Cheap baseline rows** in the same table: screen-v1 alone (forwarded = positive), out of fold: recall 0.94 at 0.80 forwarding; gaming recall 0.58 at 0.60; with precision at each.
- **Decision rules:**
  - **Arm.** An arm is *acceptable* if (i) binary κ vs xhigh ≥ 0.6 (E02's acceptance bar for labels), (ii) first-attempt verifier failure ≤ 10% and fail-closed ≤ 2% of units. Let *best* be the arm with the highest positive recall and, separately, the highest positive precision. An acceptable arm is *within noise of the best* if, for both metrics, the paired 95% CI of (best − arm) includes 0. **Pick the fastest (lowest agent-minutes per unit) acceptable arm within noise of the best.** If none qualifies, say so: no census labeller is chosen and the next step is a stronger config or a revised brief.
  - **Batch size.** Use 25 if, for the b25 run against the same arm at 5: (i) positive recall and precision are within noise (paired CI of the difference includes 0), (ii) verifier rates stay under the limits above, and (iii) there is no late-batch drop: on units at positions 13–25 of the actual labelling order (rank of first-attempt file mtime within the run), weighted binary agreement with xhigh in the b25 run minus the same units' agreement in the 5-unit run has a paired 95% CI that does not lie wholly below 0. Otherwise use 5.
  - **Gate.** The recall cost is *within noise* if its point estimate is no larger than the half-width of (a)'s positive-recall 95% CI (a gated recall can only be lower, so a CI that includes 0 is not a usable test). **Use the gate only if its recall cost is within noise and the no-gate projection exceeds 10 h.** Otherwise no gate: GLiDE stays as the cheap baseline and the engine for full-scale controls (PLAN §7).
- **Error reading** (chosen arm, at its chosen batch size): all binary disagreements with xhigh, ordered by sha256("e05-disagree:" + unit_id); read the first 8 misses (xhigh positive, arm not) and the first 7 false positives (fewer if there are fewer).

## Positive result → implications
- Would see: at least one fast arm with binary κ near the 0.77 relabel ceiling, recall and precision within noise of Sol medium, verifier failures under the limits, and a projection under 10 h, ideally at batch size 25.
- Means: that arm becomes PLAN §6's cheap generative tier for the census. If the no-gate census fits overnight, every agent-day is read and GLiDE's recall loss never enters the instance count; GLiDE stays the cheap baseline and the engine for the full-scale controls. Agreement is inflated by the shared OpenAI family, so the Claude confirm tier keeps the final verdict.

## Negative result → implications
- Would see: every fast arm below κ 0.6, or recall or precision clearly below the best arm, or many verifier failures, or a projection far over 10 h even for the fastest acceptable arm.
- Means: no fast config is good enough. Options, in order: Sol medium (or Astra) on a gated census over more than one night; a revised brief; or gating with GLiDE and accepting its recall cost, measured here. A late-batch drop means batches stay at 5 and the projection uses 5.

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
