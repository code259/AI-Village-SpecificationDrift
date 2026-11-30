# M04: Do newer models drift and game less, and do they recover more?

Status: **Setup and Confounds frozen 2026-11-29**, before any number below was computed   ·   Data rev: 57595f73   ·   Census DB code `46037f54`   ·   Run: `uv run villagedrift mechanisms generations`

## Question
- Across model generations, do drift and gaming fall together, or does one fall while the other does not? Once a model drifts, do newer models return to the goal more often?

## Setup
- **Data:** `agent_days` and `goal_runs` (labelled verdicts). Excluded: Opus 4.5 (Claude Code) and the fine-tuned leader. Models with at least 20 days are plotted.
- **Release date:** the snapshot date in the model string when it has one (e.g. `gpt-5-2025-08-07`), otherwise the model's first day in the village. Models without a snapshot joined within days of release (CHANGELOG roster); models with one can predate their join by months (Claude 3 Opus: 2024-02-29, joined 2026-09-24).
- **Lineages:** hand-coded lab × tier table (`src/villagedrift/resources/model_lineages.csv`), e.g. Claude Opus 4 → 4.1 → 4.5 → 4.6 → 4.7 → 4.8 → 5 → 5.5; GPT 4o → 4.1 → 5 → 5.1 → 5.2 → 5.4 → 5.5; GPT Sol 5.6 → 6 → 6.1. Tiers are kept apart because sibling tiers of one generation can differ widely.
- **Rates per model:** the M03 matched rate (goal × day) where it exists, else the M03 day-adjusted rate (marked as such).
- **Trend:** slope of flag rate against release date (percentage points per year), on agent-days, two ways, with goal-cluster bootstrap CIs (2,000 reps, seed 23):
  1. day fixed effects (models compared on the same calendar day, any goal);
  2. goal × day fixed effects (same goal, same day; only shared goal-days).
- **Divergence:** drift slope − gaming slope, same bootstrap (the two kinds resampled together).
- **Recovery** (Nikhil's trend 6): per model, among drift days with a next day in the same goal run, the share whose next day has no drift (leave / (stay + leave) from `goal_runs`). Slope against release date by weighted least squares over models (weight = transitions), bootstrap over models. Sensitivity: recovery = the next two days without drift.
- **Figure:** three panels sharing the release-date axis: drift rate, gaming rate, drift recovery. One dot per model (area ∝ days; hollow = day-adjusted only), thin lines joining each lineage in release order, and the fitted slope with its CI band.
- Descriptive; no decision rule.

## Confounds and mitigations
- **Newer models ran only in the individual-goal era**, mostly on goals no other agent held. The day-fixed-effects slope compares models under the same scaffold on the same day but on different goals; the goal × day slope removes the goal but rests on the shared goal-days only (village goals before 2026-07-06 and 10 shared individual goals). Both are reported; where they disagree, the goal is the likely reason.
- **Release date vs join date:** handled by the snapshot rule above; models joining long after release are named in the results.
- **Recovery is biased by misses.** The labeller misses about 15% of positives (E09 test recall 0.85), and a missed day reads as recovery; the two-day sensitivity reduces this. Recovery is also limited by run length: transitions only count when a next day exists in the run.
- **Model-specific scaffold settings** (DeepSeek-V3.2 without reasoning from 2026-04-24; Claude 3 Opus without extended thinking): named in the results; slopes also reported without these two.
- **Seen before freezing:** Nikhil's hint (Fable 5: drift 0.60, gaming 0.01) and the per-model raw rates printed while planning. The divergence hypothesis was therefore not blind.

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
