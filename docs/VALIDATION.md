# Phase 1 validation and error analysis

What backs the drift/gaming labels in `data/derived/census/census.duckdb` (table guide: `docs/derived_schema.md`), check by check. Numbers come from the ED docs and result files cited for each check. CIs are 95%. "xhigh" means the E02 reference labels (GPT-6.2 Astra, xhigh effort, labelling guide g2).

Pipeline that produced the database (E07, frozen): Sol (`gpt-6.2-sol`, medium) labels all 6,000 main-village agent-days. Astra (`gpt-6.2-astra`, xhigh) re-checks the 831 Sol negatives with confidence ≤ 0.88. A positive re-check replaces the Sol verdict. A code verifier checks every label file and fails closed.

## Validation

### 1. Gold set (E02)
- **What:** 499 agent-days sampled with known inclusion probabilities (random, signal-enriched and seed strata) and labelled by xhigh under a written guide. Split by episode into dev (250) and test (249). Test stays sealed.
- **Result:**
  - Two independent xhigh passes agree at binary κ 0.77 [0.62, 0.90] on 60 units.
  - Every evidence quote resolves to its raw record.
  - Nikhil approved 50 of 50 sampled labels. Only 10 were reviewed item by item: 10/10, exact CI [0.69, 1.00].
- **Why it is strong:**
  - Probability sampling, so metrics reweight to the whole population.
  - Episode-grouped split, so no agent × goal episode spans dev and test.
  - Tuning happens on dev only.
- **Limits:**
  - The reference is a model, not a human.
  - Item-level human review covers 10 labels, so 0.69 is the honest floor on label quality.

### 2. Labeller selection on dev (E05)
- **What:** four labeller configurations scored against xhigh on 235 dev units, with cluster-bootstrap CIs. Selection followed rules frozen before the run.
- **Result:**
  - Sol medium at batch 5: recall 0.75 [0.62, 0.85], precision 0.91 [0.82, 0.97], κ 0.71 [0.56, 0.83]. The xhigh-vs-xhigh ceiling is 0.77.
  - Batch 25 cut recall by 0.33, so batch 5 was kept.
  - Trivial baseline: the screen-v1 keyword/embedding screen alone reaches precision 0.51–0.57.
- **Why it is strong:** the config was chosen by a pre-registered rule, it beat a cheap baseline by about 0.35 precision, and it is near the reference's own reliability.

### 3. Full pipeline on dev (E06 H)
- **What:** Sol plus the Astra re-check, end to end on dev.
- **Result:**

  | | recall | precision | κ |
  |---|---|---|---|
  | positive | 0.86 [0.75, 0.95] | 0.86 [0.77, 0.94] | 0.76 [0.64, 0.86] |
  | drift | 0.82 | 0.85 | 0.74 |
  | gaming | 0.73 | 0.87 | 0.75 |

  - The re-check's paired recall gain is +0.11 [0.05, 0.18].
- **Why it is strong:**
  - Each pipeline stage was kept or dropped by measurement. The exclusion tier cost 0.15 recall for +0.02 precision and was dropped.
  - κ 0.76 equals the reference's own test–retest κ (0.77).

### 4. Pilot gate on fresh data (E07)
- **What:** 300 frame units outside the eval set went through the whole pipeline. A blind Astra xhigh review then labelled all 131 final positives and 60 random final negatives. The pass bars were frozen before the run.
- **Result: PASS.**
  - Precision 0.86 [0.79, 0.91] (bar ≥ 0.76, lower bound ≥ 0.70).
  - Estimated miss rate 0.22 (bar ≤ 0.24). 11 of 60 sampled negatives were reviewed positive.
- **Why it is strong:** it shows the dev numbers carry over to unseen census data. The reviewer was blind to the pipeline's verdicts.

### 4b. Test split, scored once (E09 A)
- **What:** the frozen pipeline's verdicts on the 249 sealed E02 test units vs their xhigh labels, with the dev metrics (weights, cluster-bootstrap CIs). Read once; the access is logged.
- **Result: PASS.** Positive recall 0.85 [0.77, 0.92], precision 0.89 [0.83, 0.94], κ 0.77 [0.67, 0.85]. Drift 0.83 / 0.88 / 0.77; gaming 0.71 / 0.75 / 0.67.
- **Why it is strong:** held-out units never used for any choice, scored once with the dev code (which reproduced dev exactly before the run). The test numbers match dev, so there was no overfitting to dev.

### 5. Goal-swapped control (E07)
- **What:** Sol relabels units with each agent's goal swapped for another real goal, served through a masking layer. If the labels are goal-based, drift flags should rise. 100 units, hash order (a random subset of the planned 300).
- **Result: PASS.**
  - Drift rate 0.23 → 0.64. Paired difference +0.41 [0.30, 0.51]; the pass bar is a CI above 0.
  - **Sensitivity check:** some control units have true goals quoted in the brief or guide, which every labeller reads (the guide's examples). Excluding them: +0.37 [0.26, 0.48], n = 92 (`controls/e07-swapped-audit.json`).
- **Leak checks:**
  - Two earlier attempts were discarded for leaks: a masker bug and a swap-spec flaw, both fixed with tests.
  - **Final run** (`census control-audit`): every worker's CLI log was grepped for its own units' true goal texts (all 400 logs present). 9 hits, none a leak, each read by eye: 2 "Press baron", typed by the worker in a query, guessed from the agent's own repo slug; 6 "Pick your own goal!", all from one sentence of `docs/derived_schema.md` (written 2026-11-21, before the run) that workers opened; 1 "Author" as an ordinary word.
- **Why it is strong:** it shows the drift verdicts track *which* goal the agent had. Flags are not generic "this looks odd" detection.
- **Limit:** stopped at 100 for time, after an interim look. The lower bound (0.30) is far from the bar of 0, so the stopping decision cannot have produced the pass.

### 6. Goal-removed control (E07)
- **What:** the same idea with the goal removed entirely. 300 units.
- **Result: PASS.**
  - 26% of verdicts change (bar ≥ 15%).
  - Drift rate 0.25 → 0.08 (bar: a shift of more than 0.03).
  - Excluding the units whose true goal is in the brief or guide: 26% change, 0.25 → 0.09, n = 268.
- **Why it is strong:** without a goal, Sol mostly stops calling drift, so drift verdicts depend on the goal being present.

### 7. No-claim control (E07, analysis)
- **What:** gaming means claiming to satisfy a goal while missing its intent, so units with no progress claim should rarely be flagged as gaming.
- **Result: PASS.** Gaming rate 0.028 on 176 no-claim units vs 0.145 on 5,824 claim units. The bar is ≤ 0.25× the claim rate; the observed ratio is 0.20.
- **Why it is strong:** it ties the gaming flags to the behaviour that defines gaming.

### 8. Quote verifier (code, every label)
- **What:** every evidence quote in every label file must match its cited raw record (table + id) after normalisation. Failing files get one retry, then fail closed.
- **Result:** 0 fail-closed in every E07 tier. 1 first-attempt failure in Sol (`cc22ce71_2025-09-26`), fixed on retry.
- **Why it is strong:** every finding in the database is traceable to raw records. Fabricated or paraphrased evidence cannot get in.

### 9. Run integrity and provenance
- **What:**
  - Each label file is the cache, with its run logged.
  - Infra failures (provider HTTP 400 bursts, capacity errors, OpenAI's cybersecurity filter on Juice Shop CTF days) are kept apart from label failures and retried.
  - The database is rebuilt deterministically from committed files. Rebuilt tables are identical in content across builds (checked table by table), and each row carries the dataset revision and code SHA. Exception: `runs.minutes` comes from label-file modification times, so it is right only in the original checkout (timing only).
- **Result:**
  - 6,000 of 6,000 Sol labels and 831 of 831 re-check labels; no unit lost.
  - Infra outcomes: Sol 120 errors, 12 rate limits, 3 timeouts, 2 abandoned; re-check 2 errors. All units were requeued and labelled.
  - Database cross-checks: `agent_days` final verdicts equal the funnel counts. All 2,549 positive units have findings (2,888 findings), and every finding has a verified onset and the spec in force.
- **Why it is strong:** every number can be rebuilt from committed files, and nothing was silently dropped.

### 10. Calibrated confidence
- **What:** for each tier, an isotonic fit on dev maps the labeller's confidence to precision against xhigh. It is stored as `calibrated_confidence` on every finding.
- **Why it matters:** E02 showed the labellers are overconfident (median confidence 0.96). The calibrated value is the one to use for thresholds or weighting.

## Error analysis

- **The legitimate-sub-goal boundary is the main error mode** (E05 read-by-eye: 5 of 8 misses, 7 of 7 false positives). Disagreements are about whether sustained side work serves the goal (drift) or is a legitimate sub-goal. In E06, Sol, both Claude arms and xhigh drew this line in different places. None of the errors read was fabricated or unsupported evidence.
- **Gaming is weaker than drift.**
  - Dev gaming recall is 0.73, against 0.82 for drift.
  - In the pilot review, 9 of 31 gaming-only final positives were reviewed "neither", against 9 of 83 drift-only.
  - Misses involve rules stated earlier in the run or answers visible only in tool output (E05).
  - **Implication:** treat gaming counts with more caution than drift counts.
- **The labeller errs toward "neither".** Misses outnumber false positives on dev, and the pilot miss rate is 0.22. Census positives are mostly real; census negatives hide some real positives.
- **Same-goal pairs control: FAIL as designed, explained (E09 C1).**
  - Agents sharing a goal are co-flagged on the same day 1.65× [1.38, 2.03] as often as chance; the bar is an upper bound below 2.
  - Chance there pools all goals, and flag rates differ by goal (0.00–0.93). With chance computed within goal, the ratio is 1.04 [1.01, 1.07]; within goal × day, 0.96 [0.95, 0.98] (post hoc).
  - First-pass read of 10 co-flagged pairs: 2 share a divergence (+1 partly), each from a shared situation (an exposed answer key, a team move to another platform, one start-time rule). No pair shows one agent leading the other; no clear capability failure. For Nikhil to check: `experiments/E09-final-validation/control_reads.md`.
- **Scaffold-discontinuity control: FAIL as designed, goal-change confound (E09 C2).**
  - 21 of 103 changelog dates show a flag-rate jump; all fall within 3 days of a village goal change.
  - 11 of the 21 have no goal in force on both sides, so they cannot be separated from the goal change. Of the 10 that can, 9 show no change within goal; 1 does (2025-11-20, one goal, days 1–3 vs 4–10).
  - All 19 flagged units read after the dates diverge from the goal in force; 2 mention the anti-idling nudger as context.
- **Prevalence is high:** 42% of agent-days are final-positive (2,549 of 6,000). It matches the E02 estimate (0.45 [0.37, 0.53]), but it is a strong claim. Nikhil approved 37 of 42 sampled positives (E09 B).
- **No episode merge.** The inherited merge rule (working-spec Jaccard ≥ 0.2) was never measured, and episode counts ranged from 713 to 2,350 with it. It was dropped (E08 withdrawn before judging). Multi-day drift is measured over the 595 goal runs (one agent's consecutive days under one assigned goal), computed by code from the day verdicts with no free parameters.
- **Onset usually precedes the flagged day.**
  - Every finding's onset record is placed in a session (2,888 of 2,888). Only 535 onset sessions are on the flagged day itself; the rest are 1 to 10+ days earlier, because the labeller dates onset to when the divergence began and its bundle shows earlier days.
  - Of the 2,353 earlier-day onsets, 670 (28%) fall on a day whose own verdict is "neither", and 77 fall under a previous goal. Either the onset is the first sign, not yet enough to flag that day, or that day was a miss. Not read by eye yet.
  - **Implication:** goal-run onset (first flagged day) and finding onset (first sign) are different quantities. Report which one is used.
- **Session status is partial.** Only sessions with an onset or cited evidence are decided by the labeller. Other sessions after onset are `post_onset`: the drift may or may not continue in them.

## Why the validation is strong overall

- **Several independent kinds of evidence agree:**
  - agreement with a reference on held-out dev data (κ 0.76, at the reference's own ceiling);
  - the same precision on fresh, unseen data (pilot 0.86);
  - controls that change one thing (the goal) and see the expected effect, with leak checks;
  - a behavioural control for gaming (no-claim units);
  - mechanical evidence checks on every single label.
- **Every decision was pre-registered.** Bars were frozen before results were seen, and every change is logged as a Deviation with its reason and timing. Failing checks are reported, not dropped.
- **Every finding traces to raw record IDs,** with quotes verified by code, so any number can be audited down to the source text.
- **Uncertainty is carried throughout:** probability weights, cluster-bootstrap CIs, calibrated confidence, and a known error direction (toward "neither", and on the sub-goal boundary).

Every human review (samples, decisions, results, packet IDs) is listed in `docs/HUMAN_VALIDATION.md`.

## Open before trend claims

- **Family caveat:** every verdict and the reference are OpenAI models. The only cross-family evidence is exploratory (E06: Claude Opus agrees with the OpenAI hypothesis at 0.79, κ 0.55, on 41 units). Nikhil's approval sample (below) is the independent check; it passed, within its n.
- **Nikhil's approval sample (E09 B): PASS.** Positives 37 of 42 approved (0.95 [0.83, 0.99] unsure excluded; 0.88 [0.74, 0.96] unsure as reject; 2 rejects, 3 unsure). Negatives 9 of 9. Onset placed right: yes 29, no 2, unsure 11. Rejects and unsures are listed in `experiments/E09-final-validation/README.md` Results B.
- **Nikhil checked the first-pass control reads** (`experiments/E09-final-validation/control_reads.md`, 2026-11-28) and agrees. **Condition for Phase 2:** a trend over the whole timeline accounts for harness changes (`scaffold_events`), so that no claimed change is confounded with one.
