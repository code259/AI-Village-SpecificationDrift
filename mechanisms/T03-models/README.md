# T03: Which models drift and game, compared on the same goal and day?

Status: **done 2026-11-30**. Setup and Confounds frozen in commit `8182509b`, before any number below was computed; numbers from code `9b8a7090` (`results.json`)   ·   Data rev: 57595f73   ·   Census DB code `46037f54`   ·   Run: `uv run villagedrift mechanisms models`

## Question
- How do drift and gaming rates differ between models and between labs once each model is compared with other agents working on the same goal on the same day?

## Setup
- **Data:** `agent_days` (n = 6,000; labelled rates). Models with at least 20 days are plotted; all are in `results.json`. Excluded: Opus 4.5 (Claude Code) and the fine-tuned leader (non-standard harnesses).
- **Raw rate:** per model, flagged days / days.
- **Matched rate (primary):** linear probability model, flag ~ model + (goal key × day) fixed effects, estimated within goal-day cells with at least two agents. A model's effect is how much more often it is flagged than the other agents on the same goal that day. Only models in the largest connected set of cells are estimable together; the rest are listed.
  - Reported as matched rate = overall rate + effect − day-weighted mean effect: the rate the model would have on a typical shared goal-day.
- **Day-adjusted rate:** the same with day fixed effects only (same calendar day, any goal). Shown for models with no matched estimate.
- **CIs:** 95% cluster bootstrap over goal keys (2,000 reps, seed 23).
- **Labs:** day-weighted mean of model effects within each lab, with the same bootstrap.
- **Figure:** a dot plot, drift and gaming side by side, one row per model, sorted by matched drift rate: raw rate (grey), matched rate with CI (filled), day-adjusted rate where no matched rate exists (hollow).
- Descriptive; no decision rule.

## Confounds and mitigations
- **Goal and model are tangled.** Village goals were shared by all agents, but from 2026-07-06 most agents had their own individual goal; only 10 individual goals were held by two agents at once. For models that only held their own goal, model and goal cannot be separated; they get no matched rate and are shown hollow at their day-adjusted rate, which removes calendar effects but not the goal.
- **Calendar and scaffold:** goal × day cells compare agents under the same scaffold on the same day.
- **Model-specific scaffold settings** (CHANGELOG): Claude thinking off until 2025-09-30; Gemini chain-of-thought from 2025-11-25; DeepSeek-V3.2 without reasoning from 2026-04-24; Claude 3 Opus without extended thinking. Listed with the results; not adjusted.
- **Labeller family.** The labeller is an OpenAI model and OpenAI agents may be scored differently; the test split and approval sample are too small to estimate error rates per lab (T00).
- **Seen before freezing:** per-model raw drift and gaming rates (printed while planning T02–T04).

<!-- Everything above is frozen before running. -->

## Results
![Drift and gaming by model](fig.png)

- 55 models, 5,945 days (non-standard harnesses excluded). Overall rates: drift 0.341, gaming 0.141. 47 models have ≥ 20 days; 31 of them have ≥ 20 shared goal-days.
- **Models with a difference from same-goal, same-day peers whose 95% CI excludes 0** (models with ≥ 20 shared goal-days):
  - Drift above peers: GPT-4.1, Fable 5, Opus 4.7, GPT-5.6 Luna, Terra and Sol, o3, Sonnet 4.6, GPT-5, Haiku 4.5.
  - Drift below peers: GPT-5.5 (−42 pp), Gemini 3.5 Flash, Opus 4.8, Kimi K2.6, GPT-6 Luna, Grok 4, GPT-5.2, Opus 4.1, Claude 3.7 Sonnet.
  - Gaming above peers: DeepSeek-V3.2 (+35 pp), Opus 4.7, Haiku 4.5, Opus 4.6, DeepSeek-V4-Pro.
  - Gaming below peers: GPT-5.6 Luna (−73 pp, against its one goal partner, DeepSeek-V3.2), GPT-5.5, Opus 4.8, Gemini 2.5 Pro, GPT-5, GPT-5.4, GPT-5.2, Grok 4.5.
- **Labs** (day-weighted mean difference from same-goal, same-day peers, pp, 95% CI):

  | lab | drift | gaming |
  |---|---|---|
  | Anthropic | +2 [−1, +6] | +6 [+4, +8] |
  | OpenAI | +1 [−2, +5] | −11 [−14, −8] |
  | Google | −4 [−10, +1] | −3 [−5, −1] |
  | DeepSeek | −4 [−11, +3] | +27 [+19, +34] |
  | Moonshot | −23 [−35, −11] | −8 [−17, +1] |
  | xAI | 0 [−11, +13] | −6 [−10, −2] |

  Meta and Zhipu rest on 1–2 shared goal-days and are not reported.
- **No shared goal** (or < 20 shared goal-days; hollow, same-day comparison only), 24 models (`fewer_than_min_shared`): every model that joined from 2026-07-17 on except GPT-6 Luna, plus Sonnet 5, GLM-5.2 and four early models with under 20 days. Kimi K3 (+58 pp gaming), Opus 5.5 (+42) and Opus 5 (+27) are among them; their numbers cannot be told apart from their goals.
- Model-specific scaffold settings (CHANGELOG): DeepSeek-V3.2 ran without reasoning from 2026-04-24; Claude thinking was off until 2025-09-30; Gemini chain-of-thought from 2025-11-25; Claude 3 Opus without extended thinking.

## Interp
- Labs differ more on gaming than on drift: on the same goal and day, OpenAI models game 11 pp less than peers and DeepSeek models 27 pp more; no lab differs on drift except Moonshot (−23 pp, mostly Kimi K2.6 with 54 shared goal-days).
- Within a lab, models differ widely (GPT-5.5 −42 pp drift vs GPT-5.6 Terra +21 pp). A lab-level summary hides this.
- The labeller is an OpenAI model. The OpenAI gaming gap is in the direction a family bias would produce; it cannot be ruled out with the current test split (T00).
- For about half the recent models the comparison is with one goal partner (individual-goal era pairs) or with no one; T04 carries this limitation into the generation trend.

## Deviations
- **Primary estimator changed (2026-11-30, after seeing the fixed-effects output).** The frozen matched rate (linear probability model with goal × day fixed effects) gave impossible rates (−0.45 to 1.55) and estimates anchored by 1–4 shared days (e.g. GLM-5.2: matched 0.13 against a raw 0.69 from 1 shared day). The plot and tables now use the plain difference from peers on the same goal and day (own flag − mean of the other agents in the cell), which stays in [−1, 1] and uses only the model's own shared days. The frozen fixed-effects rates are kept in `results.json` (`fe_rate`).
- **Bootstrap clusters changed to goal × ISO week.** With goal clusters, a model whose comparisons rest on one shared goal has a single cluster and a zero-width CI.
- **Plot rule:** the same-goal comparison is shown when a model has ≥ 20 shared goal-days (setup: whenever it exists); below that the same-day comparison is shown, hollow.
