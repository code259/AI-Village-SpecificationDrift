# M03: Which models drift and game, compared on the same goal and day?

Status: **Setup and Confounds frozen 2026-11-29**, before any number below was computed   ·   Data rev: 57595f73   ·   Census DB code `46037f54`   ·   Run: `uv run villagedrift mechanisms models`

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
- **Labeller family.** The labeller is an OpenAI model and OpenAI agents may be scored differently; the test split and approval sample are too small to estimate error rates per lab (M00).
- **Seen before freezing:** per-model raw drift and gaming rates (printed while planning M02–M04).

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
