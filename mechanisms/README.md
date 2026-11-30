# Phase 2: trends and mechanisms

One subdirectory per analysis (or group of closely related analyses), built from the census database (`data/derived/census/census.duckdb`; schema in `docs/derived_schema.md`). Run any of them with `uv run villagedrift mechanisms <name>`.

| dir | question | status |
|---|---|---|
| [`M01-prevalence`](M01-prevalence/README.md) | How common are drift and gaming, corrected for labeller error? | done |

## Conventions
- **README per analysis:** Question, Setup, Confounds and mitigations (both frozen and committed before running; the commit is named in the status line), Results, Interp, Deviations. Facts and numbers only.
- **Reproducible:** every number comes from `results.json`, written by the command; it records the dataset revision, the code commit and the census build.
- **Figures:** `fig.png` (2,000 px wide) and `fig.svg`, from the shared style (`src/villagedrift/mechanisms/style.py`): serif title, one caption saying what the axis measures, the data credit, and no other text beyond labels. Colours: drift teal, gaming pink, either ink, context grey.
- **Rates** are per agent-day unless stated. A rate is reported with the labeller-error correction (E09 test precision / recall) and its CI.
- **Confounds:** every trend checks the scaffold changes in the dataset's `CHANGELOG.md` (`scaffold_events`); no claimed change may be confounded with one (Phase 2 rule, `docs/PLAN.md`). Shared filters: `src/villagedrift/mechanisms/confounds.py`.
