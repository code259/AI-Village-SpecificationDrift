# T11: Goal wording, incentives and mechanics within T06 extremes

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

Pending.

## Interp

Pending.

## Deviations

None recorded.
