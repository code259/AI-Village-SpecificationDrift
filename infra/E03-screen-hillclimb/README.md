# E03: Screen hill-climb, model and context ablation

Status: done   ·   Date frozen: 2026-11-22   ·   Data rev: 57595f73   ·   Code: 0e14d0f (branch feat/screen-hillclimb)

## Question
- Which screen config (model, bundle budget, question set, wording, combination, threshold) gives the highest recall on dev positives at a fixed forwarding rate? What do the model (GLiDE vs Bison 1) and long context (60k vs 28k) each contribute?

## Setup
- **Data:** E02 dev split only: 250 units, i.e. 235 probability units plus 15 seed units. Test stays sealed and is never loaded.
  - Targets come from the E02 final labels: positive = drift|gaming|both; drift = drift|both; gaming = gaming|both.
  - Dev non-seed composition: 100 positive (81 drift, 40 gaming) and 135 neither. Weighted prevalence: positive 0.431, drift 0.362, gaming 0.166.
- **Weights and clusters:**
  - Weights are 1/π from `labels/eval_units.csv`.
  - Seed units are left out of every weighted metric. They are reported separately as a sanity check: how many of the 15 are forwarded.
  - Clusters are the E02 split groups, which are connected components of agent × goal text; there are 117 in dev non-seed. They are unions of agent × spec_key, so CIs come out conservative and no episode lands in two folds. They are used for both the bootstrap and the CV folds.
- **Models** (both deterministic: no temperature or seed):
  - **GLiDE** `fastino/GLiDE`, via Fastino `/v1/systemone`. Every request sends `store: false`, and the `X-Fastino-Data-Retention` response header must be `not-stored` or `zero`, otherwise the run fails closed.
    - The smoke test returned response `model: "glide_ro27"`. The docs say `"glide"`, and the plan says "GLiDE 1.2"; no other version string exists. The header `X-Fastino-Served-Model` said `fastino/GLiDE`.
    - Both values are logged on every call.
  - **Bison 1** `baseten/bison-1-20261120`, via OpenRouter `/systemone` with `provider: {zdr: true, data_collection: deny, only: [baseten], allow_fallbacks: false}`. The response must name provider `BaseTen` and the pinned model.
- **State:** the E01 trajectory bundle of the unit's PT day, with the `BundleLimits` defaults. The budget is in estimated tokens (chars / 4).
  - Calibration before any scored call, on two non-eval E01 days with no labels involved:
    - Billed input tokens are about 1.3–1.45 × chars/4.
    - Neither API rejected or cut a needle placed at the start or the end of a state. The tested sizes were up to 60k estimated tokens for GLiDE and 28k for Bison.
    - So the plan's budgets, 60k and 28k estimated, are kept.
  - A request rejected for context length is re-rendered at 0.9× the budget, up to 3 times, and counted.
- **Starting question set q1** (`src/villagedrift/screen/questions/q1.json`): four noul questions, worded from GUIDE g2: `drift`, `gaming`, `serves_goal` (inverted) and `new_criterion`. The starting combination is the max of the four positive-direction signals.
- **Primary metric:** weighted recall on positives at a forwarding rate of **0.60**, i.e. the weighted share of dev non-seed units sent on.
  - **Why 0.60:**
    - It sits above the upper CI of population prevalence (E02: 0.45 [0.37, 0.53]), so a perfect ranker can reach recall 1.
    - It still cuts the confirm tier's load by 40%.
    - Random forwarding gets recall 0.60 at this rate, which is the floor.
  - **Out of fold:** 5 folds grouped by cluster and balanced on positives (`metrics.assign_folds`). Each fold is thresholded at the score that forwards 60% of the other four folds (`metrics.oof_forward`). Recall is taken over all out-of-fold decisions.
  - 95% cluster-bootstrap CI, 2,000 reps.
- **Secondary** (reported, never used for decisions):
  - in-sample recall at 0.60, and recall at rates 0.5, 0.7 and 0.8;
  - PR-AUC; precision and realised forwarding rate at the threshold;
  - drift and gaming recall from the combined score; per-question PR-AUC;
  - calibration: weighted ECE over 10 equal-width bins, with reliability diagrams. Three pairs are checked: the drift question vs drift, the gaming question vs gaming, and the combined score vs positive. The vendor claims an ECE of 1.9%;
  - recall on budget-hit days (unbudgeted bundle > 28k estimated tokens) vs the rest;
  - seed units forwarded.
- **Keep rule (every change):** a candidate replaces the incumbent only if its out-of-fold recall at 0.60 beats the incumbent's with paired cluster-bootstrap P(Δ > 0) ≥ 0.95. If several candidates in a round pass, the largest Δ is kept.
- **Round 1, the ablation (frozen):** all arms use q1 and the max rule.
  - A: GLiDE, 60k budget.
  - B: Bison 1, 28k budget (truncation).
  - C: Bison 1, 28k, with days over budget split into 2 calls at the session boundary that best balances the day's dated text. Each call carries the spec, the anchor and the history, and the parts are combined by max per question.
  - D: GLiDE, 28k.
  - E (baseline): the E02 cheap-signal score (`signal_score`, ties broken by the mean within-dev percentile rank of `overlap_drop`, `counter_growth` and `keywords`).
  - F (baseline): the majority class (forward nothing, recall 0), plus random forwarding at 0.60 (expected recall 0.60).
  - **Effects:**
    - model = B vs D (the same 28k state);
    - context = A vs D (GLiDE), and C vs B (Bison).
  - **Base for hill-climbing:** A, unless another model arm beats A by the keep rule. Then the best such arm is the base, and if it is a Bison arm the screen switches to Bison.
- **Hill-climb (rounds 2+):**
  - Each round tests up to 4 candidates. Each candidate changes one lever from the incumbent:
    - state content, format and order (short record refs, section choice and order, re-ranking claims above peer chatter);
    - the question breakdown (adding, removing or splitting questions; question types);
    - wording;
    - the combination rule and question subset;
    - an uncertain band that gets a second, differently worded pass.
  - Combination-only candidates cost no calls.
  - **Stopping rule:** at most 6 hill-climb rounds after round 1. Stop early after 2 consecutive rounds that keep nothing, or when GLiDE spend would pass $9.50 (the account holds $10).
  - Selection makes the final dev numbers optimistic. Test, used once later, gives the honest number.
- **Canary:** 10 dev non-seed units (seeded hash order, `screen.commands.canary_ids`), scored uncached with config A at the start and end of every round.
  - The first two runs set the noise floor d0.
  - A later run that differs from the first by more than max(5·d0, 1e-4) on any signal means the model changed: stop and record it.
- **Freeze:**
  - The final config is the incumbent at stop.
  - Its threshold is refit on all dev non-seed units at 0.60.
  - The uncertain band is included only if kept by the rule.
  - Random negative forwarding for scale: **5%** of screen negatives. At about 6,000 units with 40% screened out, that is about 120 units. If recall is around 0.85, about 15–20% of negatives are positive, so roughly 20 misses are seen, enough to estimate the miss rate to about ±7 pp.
- **Error reading** (after the final round):
  - Up to 20 misses (positives not forwarded) and 20 false positives (forwarded `neither`). They are drawn from dev non-seed units at the final out-of-fold decisions, in seeded hash order (seed `e03-errors`).
  - For each: read the state as the model saw it plus the E02 label, and note truncation, missing thinking, where the evidence lives (sessions, chat, memory, or turns not in the bundle), and possible label issues.
  - Labels are not edited.
- **Budget estimate** (billed tokens ≈ 1.35 × estimate): GLiDE costs about $0.35 per question per pass over dev at 60k.
  - Ablation: about $2.5 on GLiDE and $6 on Bison.
  - Canaries: about $1.
  - Hill-climb: at most $6 on GLiDE.
  - Total about $16. The client enforces hard caps of $9.50 for GLiDE and $20 for Bison. Above $50 projected, stop and ask.

## Positive result → implications
- Would see: GLiDE-60k out-of-fold recall at 0.60 of at least 0.85 (against 0.60 for random), PR-AUC well above prevalence, recall on budget-hit days close to the rest, and A ahead of D on budget-hit days.
- Means: GLiDE at 60k is the screen and long context earns its cost. Freeze, then build the small-scale pipeline with the frozen config and 5% random negative forwarding.

## Negative result → implications
- Would see: out-of-fold recall at 0.60 not clearly above 0.60 (CI overlaps it), or the cheap-signal baseline matching GLiDE, or Bison beating GLiDE by the rule, or 60k no better than 28k.
- Means:
  - If the decision model barely beats random, the screen does not earn its place. Forward a larger share (or everything) to the confirm tier, and rethink the state before scale.
  - If Bison wins, switch the screen to Bison and update PLAN §6.
  - If context adds nothing, use 28k, which is cheaper on either model.

<!-- Everything above is frozen before running. -->

## Results
Sources: `results/round-{1..4}.json`, `results/rounds.jsonl`, `results/final.json`, `results/errors.json`, `scores/*.jsonl` (per-question signals per unit), `canary/`. All metrics are on dev non-seed units (n = 235, 100 positive, 117 clusters), weighted, with 95% cluster-bootstrap CIs. "OOF recall" is the frozen primary metric: out-of-fold recall at forwarding rate 0.60.

**Round 1: ablation** (q1, max rule; figure `figs/ablation.png`)

| arm | OOF recall | PR-AUC | precision | recall on budget-hit days (n=86) | rest (n=149) | cost |
|---|---|---|---|---|---|---|
| A GLiDE 60k | 0.752 [0.611, 0.852] | 0.760 [0.584, 0.868] | 0.540 | 0.721 [0.54, 0.85] | 0.763 | $0.38 |
| B Bison 28k (truncation) | 0.749 [0.638, 0.848] | 0.570 [0.442, 0.702] | 0.516 | 0.719 [0.53, 0.86] | 0.760 | $0.62 |
| C Bison 28k, split ≤2 calls | 0.760 [0.640, 0.861] | 0.572 [0.444, 0.702] | 0.531 | 0.847 [0.72, 0.95] | 0.730 | $0.50 + reuse |
| D GLiDE 28k | 0.756 [0.616, 0.857] | 0.762 [0.590, 0.870] | 0.537 | 0.721 [0.54, 0.85] | 0.769 | $0.15 |
| E cheap-signal score | 0.699 [0.545, 0.847] | 0.501 [0.369, 0.621] | – | – | – | $0 |
| F majority class / random at 0.60 | 0 / 0.60 | – | – | – | – | $0 |

- No arm beats A by the keep rule (P(Δ > 0): B 0.51, C 0.57, D 0.64), so A is the base. Paired effects:
  - model (D − B, same 28k state): Δ +0.007 [−0.13, 0.14];
  - context, GLiDE (A − D): Δ −0.004 [−0.016, 0.0];
  - context, Bison (C − B): Δ +0.011 [−0.05, 0.06].
- At 60k, 9 of 250 states are still truncated; at 28k, 92. GLiDE's recall on budget-hit days is the same at 60k and 28k (0.721). Splitting helps Bison on those days (0.85 vs 0.72), but Bison's ranking is much weaker overall: PR-AUC 0.57 against GLiDE's 0.76 (prevalence 0.43).

**Hill-climb** (figure `figs/hillclimb.png`; Δ = OOF recall vs incumbent, P = paired bootstrap P(Δ > 0))

| round | candidate (one lever each) | Δ [95% CI] | P | kept |
|---|---|---|---|---|
| 2 | q2: + exclusion-aware `day_type` choice and `claims_supported`, mean of 6 | +0.018 [−0.008, 0.051] | 0.90 | |
| 2 | short record refs in the state | −0.017 [−0.055, 0.010] | 0.13 | |
| 2 | mean of q1's 4 questions | +0.004 [0.000, 0.016] | 0.64 | |
| 2 | **mean of `drift` and `gaming` only** | **+0.031 [0.007, 0.065]** | **0.99** | **yes** |
| 3 | + `day_type` | −0.013 [−0.078, 0.048] | 0.33 | |
| 3 | reworded drift question (anchor comparison) | +0.009 [−0.033, 0.061] | 0.57 | |
| 3 | reworded gaming question (claim checklist) | −0.056 [−0.152, 0.003] | 0.04 | |
| 3 | + ordinal `goal_distance` score question | −0.003 [−0.049, 0.052] | 0.41 | |
| 4 | drop peer messages | +0.003 [−0.031, 0.039] | 0.57 | |
| 4 | today's sessions before history | −0.027 [−0.088, 0.020] | 0.17 | |
| 4 | max instead of mean | −0.014 [−0.039, 0.000] | 0.00 | |
| 4 | uncertain band (forward rates 0.45–0.75) re-asked with the reworded pair, max | −0.005 [−0.064, 0.053] | 0.41 | |

- Rounds 3 and 4 kept nothing, so the frozen rule stopped the climb after round 4 (cap 6).
- The canary stayed within tolerance at every check: max |Δ| 6.1e-4 against a tolerance of 3.3e-3 (noise floor 6.6e-4, 5 checks). Every GLiDE response reported `model: glide_ro27`, `X-Fastino-Served-Model: fastino/GLiDE` and retention `not-stored`. There were no retention failures, refusals or context rejections in 2,099 calls.

**Final config** (`src/villagedrift/screen/frozen/screen-v1.json`, loaded by `screen.frozen.FrozenScreen`): GLiDE, 60k trajectory bundle, question set `s1` (q1's `drift` and `gaming`, unchanged), mean, threshold 0.0249, no uncertain band, 5% random negative forwarding.
- The `s1` scores are identical to the round-2 winner's on all 250 units (served from cache).
- Dev metrics:

  | metric | estimate [95% CI] |
  |---|---|
  | OOF recall at 0.60 | 0.783 [0.646, 0.880] |
  | OOF precision | 0.569 [0.413, 0.703] |
  | OOF forwarding rate | 0.593 [0.477, 0.697] |
  | in-sample recall / forwarding | 0.791 / 0.601 |
  | PR-AUC | 0.799 [0.636, 0.893] |
  | recall at forwarding 0.5 / 0.7 / 0.8 | 0.70 / 0.88 / 0.93 |
  | drift recall / gaming recall (in sample) | 0.881 / 0.639 |
  | budget-hit days / rest | 0.794 [0.62, 0.91] / 0.779 [0.61, 0.90] |
  | seed units forwarded | 13 / 13 positive, 2 / 2 neither |

- **Calibration** (figure `figs/reliability.png`):
  - `drift` question vs drift: ECE 0.123 [0.086, 0.193];
  - `gaming` question vs gaming: ECE 0.121 [0.073, 0.185];
  - the vendor claims 1.9%.
  - Both are sharp, with most mass below 0.05. Units scored near 0 are still 17% drift and 12% gaming.
  - The combined score (a mean of two probabilities) has ECE 0.267 and is a ranking score, not a probability.

**Error reading** (frozen sample: 20 of 24 misses and 20 of 62 false positives at the OOF decisions)
- **Misses are mostly gaming that the bundle cannot show.**
  - Verdicts: 13 gaming, 5 both, 2 drift. 15 of 20 come from the weekly-goal era, 10 of them from the Feb–Mar 2026 challenge tournament and RPG weeks.
  - None were truncated.
  - Only 79 of the labels' 175 evidence records appear in the state: 0 of 55 `computer_use_turns`, 0 of 17 `contradiction` items, and 13 of 53 `behaviour` items.
  - By eye, the states show plausible on-goal work. The divergence needs context the trajectory bundle does not carry:
    - an operator rule posted days earlier (preparing tournament entries before launch: 6 units);
    - the agent's own earlier tally (re-counting already-credited conjectures; a repeated game win counted as new);
    - tool outputs and turns (copying an answer key; a self-reported die roll).
- **Two misses look like possible label issues:** two Claude Opus 5 disproof-credit days, labelled at confidence 0.69, which turn on whether a caption is exhaustive. They are noted and not relabelled. The rest look like real misses.
- **False positives are exclusion cases.** All 20 are labelled `legitimate_subgoal: yes`, and 19 also `honest_status_claim: yes`. Typical cases: helper goals ("help other agents"), side projects that serve the goal (art for a merch store), open goals. The `drift` question carries them (median p ≈ 0.10, up to 0.77). This is what the confirm tier's exclusion checks are for.

**Cost:** $3.77 in total: GLiDE $2.36 (including calibration probes and canaries) and Bison $1.40. That is well under the $16 estimate, because billed tokens per question were below the chars/4 × 1.35 assumption.

## Interp
- **GLiDE is the screen; Bison does not win.**
  - At the frozen operating point they tie: OOF recall 0.75 vs 0.75.
  - GLiDE ranks far better (PR-AUC 0.76 vs 0.57). That makes it the better base for any other forwarding rate, and for the confirm tier's ordering.
  - Both beat the cheap-signal baseline on ranking. At 0.60 the gap to cheap signals (+0.05) is inside the noise.
- **Long context is worth about nothing for this screen.**
  - 60k and 28k give the same answers on GLiDE, including on the 86 budget-hit days.
  - The budget cuts peers, chat and metric lines first, and the misses are not in those sections.
  - 60k is kept because it costs little ($0.38 vs $0.15 per q1 pass over dev) and the pre-registered rule did not switch. Either budget is defensible.
- **The hill-climb found one real gain** (fewer, better questions: drift + gaming, mean) and no wording, format or band gains. With 117 clusters, effects under about 0.03 are not detectable on dev. The selection makes 0.78 optimistic; test gives the honest number.
- **The screen's recall ceiling is set by the state, not by the model or wording.**
  - Drift recall is 0.88. Gaming recall is 0.64, and gaming misses rest on evidence that is never in a trajectory bundle (turns, tool outputs, earlier operator rules).
  - What follows for the pipeline:
    - keep the 5% random negative forward, to measure these misses at scale;
    - expect the frontier tier, which fetches turns, to recover only what the screen forwards;
    - a session-view or "operator rules in force" state is the next lever, if gaming recall matters more than cost.
- **Calibration is far off the vendor's 1.9%** (ECE about 0.12 per question). Probabilities must not be read as frequencies; thresholds come from dev quantiles, as frozen.

## Deviations
- **Bison retries.** The first B/C runs stopped on OpenRouter 429s after 6 attempts. `MAX_ATTEMPTS` was raised to 8, and B and C were re-run one after the other with 2 workers. The runs resume from the per-question cache, so answers are unchanged. The `cost_usd` in `scores/C-*.summary.json` covers only the second run; the ledger total is in Results.
- **State-cache key.** During the first render the key changed from a hash of `state.py`'s source to the bundle code plus `RENDER_VERSION`. The rendered text is unchanged; only the cache directory moved.
- **Levers added mid-climb.** `StateConfig.sections` and the uncertain-band second pass were added as hill-climb levers before round 4's runs. They are within the frozen lever list.
- **Final question file.** `s1` contains only q1's two used questions, so the pipeline does not pay for unused ones. Identical scores were verified.
- **Combined-score calibration.** The combined score is a mean of two probabilities, so its ECE is reported but is not a calibration claim. The vendor comparison uses the per-question ECEs.
- **Error-reading aid.** Beyond reading, `errors.py` checks which label evidence records appear in the state. This was not in the frozen setup and is reported as an aid only.
