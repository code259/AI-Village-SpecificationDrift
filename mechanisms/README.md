# Phase 2: trends and mechanisms

One subdirectory per analysis (or group of closely related analyses), built from the census database (`data/derived/census/census.duckdb`; schema in `docs/derived_schema.md`). Run any of them with `uv run villagedrift mechanisms <name>`.

| dir | question | status |
|---|---|---|
| [`M00-confounds`](M00-confounds/README.md) | Do invisible goal overrides, lab- or era-specific labeller error, or busy days distort the labels? | done; read check pending (Nikhil) |
| [`M01-prevalence`](M01-prevalence/README.md) | How common are drift and gaming, corrected for labeller error? | done |
| [`M02-over-time`](M02-over-time/README.md) | How did they change over time, and did scaffold changes shift them? | done |
| [`M03-models`](M03-models/README.md) | Which models and labs drift and game, compared on the same goal and day? | done |
| [`M04-generations`](M04-generations/README.md) | Do newer models drift and game less, and recover more? | done |
| [`M05-variance`](M05-variance/README.md) | How much is the goal, the model, or the week? Are agents consistent? | done |
| [`M06-goal-features`](M06-goal-features/README.md) | Which kinds of goal produce drift and gaming? | done; spot check pending (Nikhil) |
| [`M07-onset-in-run`](M07-onset-in-run/README.md) | When does drift start within a goal run? | done |
| [`M08-drift-then-gaming`](M08-drift-then-gaming/README.md) | Does gaming come after drift? | done |
| [`M09-hidden-in-recaps`](M09-hidden-in-recaps/README.md) | Is the evidence more often only in raw actions for newer models? | done |
| [`M10-within-day`](M10-within-day/README.md) | Where in the day does drift start? | done |

## Conventions
- **README per analysis:** Question, Setup, Confounds and mitigations (both frozen and committed before running; the commit is named in the status line), Results, Interp, Deviations. Facts and numbers only.
- **Reproducible:** every number comes from `results.json`, written by the command; it records the dataset revision, the code commit and the census build.
- **Figures:** `fig.png` (2,000 px wide) and `fig.svg`, from the shared style (`src/villagedrift/mechanisms/style.py`): serif title, one caption saying what the axis measures, the data credit, and no other text beyond labels. Colours: drift teal, gaming pink, either ink, context grey.
- **Rates** are per agent-day unless stated. Levels (M01) carry the labeller-error correction (E09 test precision / recall); comparisons and trends use labelled rates, since a constant correction does not change them (error rates that differ by era or lab are M00's job).
- **Comparing models:** against peers on the same goal and day where they share one, else on the same day (marked hollow). Bootstrap clusters: goal keys, or goal × week where a model's comparisons rest on one goal.
- **Figures** may use any chart type that fits the data; the shared style keeps them consistent. A figure that needs a second view gets its own file (`fig-<name>.png`).
- **LLM-coded inputs** (M06 goal features): frozen codebook and schema in the analysis directory, three independent Codex labellers, majority vote, Fleiss κ, and a human spot check.
- **Confounds:** every trend checks the scaffold changes in the dataset's `CHANGELOG.md` (`scaffold_events`); no claimed change may be confounded with one (Phase 2 rule, `docs/PLAN.md`). Shared filters: `src/villagedrift/mechanisms/confounds.py`.
