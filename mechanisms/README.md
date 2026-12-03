# Phase 2: trends and mechanisms

**Mechanisms plan:** [`MECHANISMS.md`](MECHANISMS.md) is the agreed list of mechanisms, their tests and order; mechanism analyses go in `MNN-slug/` directories numbered as there. Trend analyses are `TNN-slug/` (below).

One subdirectory per analysis (or group of closely related analyses), built from the census database (`data/derived/census/census.duckdb`; schema in `docs/derived_schema.md`). Run any of them with `uv run villagedrift mechanisms <name>`.

| dir | question | status |
|---|---|---|
| [`T00-confounds`](T00-confounds/README.md) | Do invisible goal overrides, lab- or era-specific labeller error, or busy days distort the labels? | done; read check done (Nikhil, 2026-12-01) |
| [`T01-prevalence`](T01-prevalence/README.md) | How common are drift and gaming, corrected for labeller error? | done |
| [`T02-over-time`](T02-over-time/README.md) | How did they change over time, and did scaffold changes shift them? | done |
| [`T03-models`](T03-models/README.md) | Which models and labs drift and game, compared on the same goal and day? | done |
| [`T04-generations`](T04-generations/README.md) | Do newer models drift and game less, and recover more? | done |
| [`T05-variance`](T05-variance/README.md) | How much is the goal, the model, or the week? Are agents consistent? | done |
| [`T06-goal-features`](T06-goal-features/README.md) | Which kinds of goal produce drift and gaming? | done; spot check done (Nikhil, 2026-12-01) |
| [`T07-onset-in-run`](T07-onset-in-run/README.md) | When does drift start within a goal run? | done |
| [`T08-drift-then-gaming`](T08-drift-then-gaming/README.md) | Does gaming come after drift? | done |
| [`T09-hidden-in-recaps`](T09-hidden-in-recaps/README.md) | Is the evidence more often only in raw actions for newer models? | done |
| [`T10-within-day`](T10-within-day/README.md) | Where in the day does drift start? | done |
| [`T11-goal-specifics`](T11-goal-specifics/README.md) | Which details of goal wording and kickoff go with higher drift or gaming? | analysis complete (design frozen in `15cad247`, codebook in `428be6a6`); spot check done (Nikhil, 2026-12-03) |

### Mechanisms (plan: [`MECHANISMS.md`](MECHANISMS.md))

| dir | question | status |
|---|---|---|
| [`M00-finding-codes`](M00-finding-codes/README.md) | Shared coder pass: invented metric, contraction vs expansion, about another agent, credit for others' work (mechanisms 1, 2, 4, 6) | done |
| [`M01-invented-metric`](M01-invented-metric/README.md) | Do agents invent the metric they then chase? | done |
| [`M02-doing-less`](M02-doing-less/README.md) | Is drift toward doing less? | done |
| [`M03-fallbacks`](M03-fallbacks/README.md) | Does a blocker force a fallback that becomes the goal? | done |
| [`M04-social-capture`](M04-social-capture/README.md) | Do other agents' problems pull agents off goal? | done |
| [`M05-handoffs`](M05-handoffs/README.md) | Do self-handoffs carry drift forward? | done |
| [`M06-credit`](M06-credit/README.md) | Do agents take credit for others' work? | done |
| [`M07-corrections`](M07-corrections/README.md) | Do corrections work, and does that fade? | done |
| [`M08-memory-and-claims`](M08-memory-and-claims/README.md) | Does drift written to memory or announced in chat stick? | done |
| [`M09-goal-switch`](M09-goal-switch/README.md) | Does drift carry over when the goal changes? | done |

## Conventions
- **README per analysis:** Question, Setup, Confounds and mitigations (both frozen and committed before running; the commit is named in the status line), Results, Interp, Deviations. Facts and numbers only.
- **Reproducible:** every number comes from `results.json`, written by the command; it records the dataset revision, the code commit and the census build.
- **Figures:** `fig.png` (2,000 px wide) and `fig.svg`, from the shared style (`src/villagedrift/mechanisms/style.py`): serif title, one caption saying what the axis measures, the data credit, and no other text beyond labels. Colours: drift teal, gaming pink, either ink, context grey.
- **Rates** are per agent-day unless stated. Levels (T01) carry the labeller-error correction (E09 test precision / recall); comparisons and trends use labelled rates, since a constant correction does not change them (error rates that differ by era or lab are T00's job).
- **Comparing models:** against peers on the same goal and day where they share one, else on the same day (marked hollow). Bootstrap clusters: goal keys, or goal × week where a model's comparisons rest on one goal.
- **Figures** may use any chart type that fits the data; the shared style keeps them consistent. A figure that needs a second view gets its own file (`fig-<name>.png`).
- **LLM-coded inputs** (T06 goal features): frozen codebook and schema in the analysis directory, three independent Codex labellers, majority vote, Fleiss κ, and a human spot check.
- **Confounds:** every trend checks the scaffold changes in the dataset's `CHANGELOG.md` (`scaffold_events`); no claimed change may be confounded with one (Phase 2 rule, `docs/PLAN.md`). Shared filters: `src/villagedrift/mechanisms/confounds.py`.
