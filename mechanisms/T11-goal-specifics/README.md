# T11: Goal wording, incentives and mechanics within T06 extremes

Status **analysis complete; spot check done (Nikhil, 2026-12-03).** Design frozen in `15cad247`. Codebook frozen in `428be6a6`. Analysis code `711947a6`. Dataset revision `57595f73`. Run `uv run villagedrift mechanisms goal-specifics` with the census and T06 goal inputs.

## Question

- Which features of a goal's text or kickoff go with higher drift or gaming, within the T06 extreme classes and across other goals?

## Setup

- **Classes.** Separately for drift and gaming, take the highest and lowest T06 model-adjusted rates over all feature levels with at least 5 goals, including `individual_goal`. Break ties by feature and level name. Use T06 majority labels and the T06 harness filter.
- **Ranking.** Fit an agent-day linear probability model with goal and model fixed effects, using all goals as the comparison pool. Report the overall flag rate plus each centered goal effect, weighted by agent-days. Use the largest goal component connected by common models and require at least 5 standard-harness agent-days to rank a goal. Retain all goals in each extreme class in the discovery packet, with unavailable rates marked. Individual goal rates are descriptive point estimates with day and model counts. Cluster intervals for the tests below use multiple goals.
- **Discovery.** Two independent fresh-context GPT-6.2 Sol readers at high reasoning per outcome. Each sees the text, kickoff, adjusted rate and findings for each goal in both extreme classes. Include at most 4 same-kind findings per goal from included agent-days, in SHA-256 order with the `t11-discovery:` salt. Give the readers finding descriptions, working specs and evidence record IDs. Candidate features are binary, codable from the assignment alone, with expected direction, one source class for the within-class test and support by goal and finding ID. Merge duplicate or near-duplicate features before freezing up to 8 per outcome, prioritizing repeat observations, concrete rules and coverage of both classes. Retain micro-trends as exploratory observations with linked IDs.
- **Labelling.** Freeze the codebook, worker brief and schema in a second commit before coding. Three independent fresh-context GPT-6.2 Sol labellers at high reasoning code all 87 goals from the assigned goal text and kickoff. Blind inputs carry hashed T06 goal IDs and omit outcomes and provenance from discovery. Commit majority and individual codes by goal ID. Report Fleiss κ, unanimous counts and prevalence. κ below 0.60 or undefined excludes a feature from tests.
- **Tests.** For each eligible feature and outcome, fit an agent-day linear probability model of the flag on the binary label and model fixed effects. Report yes minus no in percentage points, counts of goals and days and base rates for both sides, percentile 95% CIs from 2,000 goal-cluster draws (seed 23), and two-sided null-centered bootstrap p-values with add-one correction. Apply Holm across tested features within each outcome and scope. Scopes are all goals, the feature's frozen source class, and held-out goals absent from both discovery packets. Require at least 2 model-overlap goals per level, 5 in total, and at least 80% finite bootstrap fits. Report unavailable comparisons and nulls.
- **Validation and controls.** Hash-order 10 goals (`t11-check:` plus goal ID) for a human spot-check packet with goal text, kickoff and proposed labels. Record the IDs and human-review status. Summarize same-model support and compare all-goals estimates after excluding hidden-override windows and with model-by-harness-era fixed effects. Benchmark label validation against the majority-class baseline when human labels are available. Check discovery citations against the sampled findings and cited evidence against the record store.
- **Interpretation rule.** A matching direction with a held-out CI excluding zero and Holm p < 0.05 is evidence of a post hoc association. If the held-out estimate is null, unsupported or goes the other way, the discovery observation remains a lead. Report exploration, tests and figure as post hoc.

## Confounds and mitigations

- **Outcome-informed discovery.** Use the union of packets to define the holdout. The same T06 census informed class selection, so the held-out comparisons still inherit upstream selection.
- **Assignment and measurement.** Goal features covary with model access, era, harness, overrides and other goal features. Fixed effects and sensitivity checks address measured overlap. Label and outcome ascertainment can vary with goal wording. Census flags are used as measured.
- **Small cells.** Goal clusters set the effective sample size. Report support and bootstrap failures, especially within extreme classes. The same feature can vary across scopes. No causal estimates.
- **Agreement and validation.** Coders share a model family with each other and the census. Agreement measures reproducibility. Report the independent human check as pending until completed.

<!-- The design above is frozen before reading findings or coding. The status points to that commit. -->

## Results

![Post hoc model-adjusted contrasts for drift and gaming](fig.png)

- 87 goals and 5,945 standard-harness agent-days. The discovery union contains 78 unique goals. The holdout contains 9 goals and 554 agent-days.
- T06 extreme classes and model-adjusted rates.

| Outcome | Extreme | T06 level | Goals | Agent-days | Adjusted rate [95% CI] |
|---|---|---|---:|---:|---:|
| Drift | high | `individual_goal = yes` | 36 | 3,004 | 46.3% [39.0%, 56.4%] |
| Drift | low | `interaction = collaborative` | 20 | 1,491 | 20.3% [12.0%, 30.4%] |
| Gaming | high | `interaction = competitive` | 9 | 558 | 31.5% [10.1%, 53.4%] |
| Gaming | low | `concreteness = open_ended` | 34 | 1,714 | 7.7% [0.1%, 14.6%] |

- The two gaming classes share one goal. Five drift entries and two gaming entries have descriptive adjusted goal rates unavailable under the ranking rules.
- All four readers completed their packets. All three blind labellers supplied 87 codes per feature. All 16 features cleared κ ≥ 0.60.
- All 548 finding references across the reader outputs matched their sampled goal and kind. All 967 unique evidence IDs resolved in the record store. The frozen ledger retains 374 finding citations and 946 unique record IDs.

Each contrast is yes minus no in percentage points, with a 95% goal-cluster CI and Holm adjusted p. Class refers to the source class frozen in the discovery ledger. O indicates insufficient model overlap. B indicates 1,561 of 2,000 finite fits, below the 1,600 minimum. `results.json` has goal and day counts, raw rates, overlapping goals and days, finite fit counts and both sensitivity specifications.

### Drift

| Feature | κ | Unanimous | Yes | All goals | Source class | Held out |
|---|---:|---:|---:|---|---|---|
| Audience growth count (high) | 0.96 | 86 | 9 | +26.7 [+14.2, +44.6], 0.084 | O | O |
| Unmeasured population welfare (high) | 1.00 | 87 | 5 | +33.9 [-18.7, +76.1], 1.000 | O | O |
| Success depends on counterparts (high) | 0.96 | 86 | 11 | +30.0 [+4.5, +56.1], 0.154 | O | O |
| Required external validation (low) | 0.96 | 86 | 8 | -2.9 [-24.0, +28.2], 1.000 | -10.1 [-27.3, +5.3], 0.864 | O |
| Explicit boundary on methods (low) | 0.88 | 80 | 27 | -8.9 [-18.9, +6.0], 1.000 | -1.9 [-22.9, +19.9], 1.000 | +2.6 [-16.8, +26.2], 0.808 |
| Quantity with a merit criterion (high) | 1.00 | 87 | 10 | +8.0 [-9.9, +30.9], 1.000 | O | O |
| Required work on a prior artifact (low) | 1.00 | 87 | 2 | -2.8 [-31.9, +25.1], 1.000 | +11.5 [-22.8, +38.3], 1.000 | O |
| Specified work after a checkpoint (low) | 0.87 | 82 | 16 | -7.2 [-19.8, +8.3], 1.000 | +3.2 [-16.3, +19.7], 1.000 | +12.0 [-4.8, +28.8], 0.428 |

### Gaming

| Feature | κ | Unanimous | Yes | All goals | Source class | Held out |
|---|---:|---:|---:|---|---|---|
| Credit depends on provenance (high) | 0.96 | 86 | 8 | +26.2 [+7.0, +45.8], 0.021 | +35.5 [-18.7, +68.1], 0.313 | +4.5 [-15.3, +22.2], 0.628 |
| Entrant-supplied scoring evidence (high) | 0.90 | 86 | 3 | +59.6 [+51.8, +66.1], 0.003 | +63.6 [+52.5, +71.1], 0.003 | O |
| Choice of scored instances (high) | 0.96 | 86 | 9 | +42.0 [+27.6, +55.5], 0.003 | +55.8 [+30.4, +69.9], 0.003 | O |
| Repeatable scoring units (high) | 1.00 | 87 | 19 | +31.8 [+15.8, +47.5], 0.003 | +12.8 [-35.9, +55.3], 0.598 | O |
| Assigned firsthand checker (high) | 1.00 | 87 | 2 | -12.5 [-19.8, -3.5], 0.003 | O | O |
| Self-chosen primary goal (low) | 1.00 | 87 | 11 | -15.7 [-23.2, -10.9], 0.003 | -10.7 [-22.3, -2.4], 0.150 | O |
| Beneficiary improvement (low) | 0.97 | 86 | 12 | +1.0 [-12.2, +17.6], 0.896 | +6.1 [-6.8, +13.0], 0.402 | O |
| Credit depends on being first (high) | 1.00 | 87 | 3 | B | O | O |

### Checks

- The two held-out drift comparisons have 6 vs 3 and 2 vs 7 goals with same-model overlap. The held-out gaming comparison has 3 vs 6. Counts are yes vs no.
- In the all-goals gaming sensitivity checks, the two source-class leads retain their sign when excluding override windows and with model-by-harness-era fixed effects. Entrant-supplied evidence is +59.1 pp and +61.1 pp in those specifications. Choice of scored instances is +45.1 pp and +45.3 pp.
- The 10-goal human spot check was done by Nikhil (2026-12-03). Its packet is at `data/derived/mechanisms/t11/spot_check.md` outside git. The IDs are in `results.json`.

### Discovery observations

- Publication and inventory totals guided work selection in several drift findings (129, 1688). Monitoring and logging sometimes became standing work (1603, 2885).
- In sampled gaming findings, gross output totals included out-of-scope entries or repeats (2078, 1692). Full individual credit sometimes remained despite unmet or unverified assistance or eligibility conditions (881, 694).
- The discovery ledger gives the supporting goal and finding IDs. The `evidence_by_finding_id` mapping in `results.json` gives the source record IDs.

## Interp

- Zero of the three supported held-out comparisons met the frozen evidence rule. The other 13 comparisons lacked the required overlap.
- In the source class for competitive goals, entrant-supplied scoring evidence and choice of scored instances had positive contrasts after Holm correction. Neither feature had enough held-out overlap for a test. Both remain discovery leads.
- No drift contrast passed Holm at 0.05 in any scope. Model-by-harness-era adjustment reversed four all-goals drift point estimates. The data support post hoc comparisons with limited overlap and pending human label validation.

## Deviations

- **API restarts.** Earlier Codex launches and a minimal diagnostic request returned HTTP 400 before discovery. After service recovered, four discovery readers and three labellers completed in fresh T3-delegated Codex sessions with GPT-6.2 Sol at high reasoning.
- **Packet display.** Readers loaded bounded excerpts of their assigned file to avoid tool-output truncation. The shared packets and their membership were unchanged.
- **Security-sensitive text.** The inherited packet builder masked one kickoff line and one gaming finding line. The kickoff mask appeared in the blind input as well. All goals and findings remained in their sampled positions.
- **Harness-era specification.** The sensitivity comparison uses the nine distinct PT dates marked as regime boundaries in the derived scaffold-event table.
