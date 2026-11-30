# M04: Do newer models drift and game less, and do they recover more?

Status: **done 2026-11-30**. Setup and Confounds frozen in commit `8182509b`, before any number below was computed; numbers from code `9b8a7090` (`results.json`)   ·   Data rev: 57595f73   ·   Census DB code `46037f54`   ·   Run: `uv run villagedrift mechanisms generations`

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
![Drift and gaming by release date](fig.png)

- 55 models, 5,945 days. Release dates: 18 models from the snapshot date, the rest from their first day. Claude 3 Opus (released 2024-02-29) joined 2026-09-24; GPT-4o, Claude 3.5 Sonnet and o1 joined 4–14 months after release.
- **Slopes against release date** (pp per year of release date, goal-cluster 95% CI):

  | fixed effects | drift | gaming | drift − gaming |
  |---|---|---|---|
  | day | −3 [−25, +12] | +6 [−5, +16] | −9 [−34, +10] |
  | goal × day | −8 [−22, +4] | −6 [−24, +5] | −2 [−24, +23] |
  | day, without DeepSeek-V3.2 and Claude 3 Opus | −9 [−32, +10] | **+10 [+2, +19]** | −19 [−44, +3] |
  | goal × day, without them | −11 [−24, +2] | +2 [−2, +7] | −13 [−27, +1] |

- **Within lineages** (same-day or same-goal difference, release order):

  ![Lineages](fig-lineages.png)

  - GPT 4.1 → 5.5: drift falls from +52 to −42 pp (5 +12, 5.1 −2, 5.2 −13, 5.4 −10); gaming stays below 0.
  - Claude Opus 4 → 4.8: drift near 0 until 4.7 (+24), then 4.8 at −27; gaming above 0 through 4.7, then −15 at 4.8. Opus 5 and 5.5 (no shared goal) have the highest Opus gaming (+27, +42).
  - Claude Sonnet 4.5 → 5.5: drift falls after 4.6 (+13 → −26 → −54 pp, the last two without a shared goal).
- **Recovery from drift** (next active day in the same goal run has no drift):

  ![Recovery](fig-recovery.png)

  - Pooled 0.20 (45 models with ≥ 5 transitions); slope −9 pp/year [−19, +3].
  - Two-day version: pooled 0.11; slope −7 pp/year [−14, +1].

## Interp
- No slope of drift or gaming against release date has a CI that excludes 0 in the frozen analysis. The divergence Nikhil hypothesised (gaming falls with newer models, drift does not) is not seen: the point estimates go the other way (drift down, gaming up) and the intervals cover zero.
- Without the two models with unusual scaffold settings, newer models game more than same-day peers (+10 pp per year, day fixed effects), but not when compared on the same goal (+2 [−2, +7]). The goals newer models were given (mostly unshared individual goals) are the likely source.
- Lineages move in different directions: drift falls along GPT and Sonnet, gaming rises in the newest Opus models. A single "newer models" trend averages these.
- Recovery is low throughout (1 in 5 drift days is followed by a day without drift) and does not rise with newer models; if anything it falls.
- The Fable 5 hint (drift high, gaming near 0) holds for Fable 5 (+37 pp drift, 0 gaming on the same goal and day) but does not generalise to its lineage or to newer models.

## Deviations
- **Per-model points are M03's peer differences, not rates** (follows M03's estimator change): the y-axis is percentage points vs peers. Slopes are as frozen.
- **Lineage lines moved to their own figure** (`fig-lineages.png`): drawn on the main figure they crossed and obscured the points.
- **Recovery uses models with ≥ 5 transitions** (not stated in the setup) so that single transitions do not give rates of 0 or 1.
