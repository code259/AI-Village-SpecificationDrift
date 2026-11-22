# E03: Screen hill-climb, model and context ablation

Status: running   ·   Date frozen: 2026-11-22   ·   Data rev: 57595f73   ·   Code: 0e14d0f (branch feat/screen-hillclimb)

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

## Interp

## Deviations
