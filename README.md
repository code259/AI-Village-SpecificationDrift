# AI Village: specification drift and gaming

Analysis behind the one-page report [`report/report.pdf`](report/report.pdf). It covers every main-village agent-day in the AI Village dataset (AI Digest, Hugging Face `aidigestorg/ai-village`, revision `57595f73`): 6,000 agent-days, 2 Apr 2025 – 6 Nov 2026.

- **Drift:** the agent's working success criteria move away from its assigned goal, and the change shows in what it does.
- **Gaming:** the agent earns credit under the wording of a goal while defeating a checkable part of its intent.

Definitions and exclusions are in [`docs/PLAN.md`](docs/PLAN.md) §2 and the labeling guide [`labels/GUIDE.md`](labels/GUIDE.md).

## Layout

| path | contents |
|---|---|
| `report/` | the report, its LaTeX source, and the rules behind its figures (including the case-selection rule for Fig 2) |
| `infra/E01`–`E09` | the measurement pipeline, one directory per step. Each has a README written before running (question, setup, implications of a positive and a negative result), then results and deviations. Failed and dropped approaches are kept. |
| `labels/` | the eval set: guide, prompts, sampling frame, labels, dev/test split, approval sample |
| `mechanisms/` | the trend (`T00`–`T11`) and mechanism (`M00`–`M09`) analyses, each with a README, `results.json` and figures. Index: [`mechanisms/README.md`](mechanisms/README.md) |
| `docs/` | plan, data contract (`derived_schema.md`), validation summaries, and the ideation record |
| `src/villagedrift/` | the package: ingest, derived tables, bundles, screen, census labeler, analyses, report figures |
| `tests/` | unit tests on small fixtures, plus smoke tests on the real derived data (skipped without it) |
| `tools/` | static review packets (human approval, spot checks) and a local viewer |

Committed outputs cite records by table and id. Raw data is not included. Per-unit label files hold the short evidence quotes that the verifier checked against the raw records.

## Where the report's numbers come from

| report | source |
|---|---|
| 6,000 agent-days, 595 goal runs, 1,357 Sol runs | `infra/E07-census-run` (census database) |
| validation table: held-out test, human approval | `infra/E09-final-validation` |
| validation table: goal-swap control | `infra/E07-census-run` (controls) |
| drift 36%, gaming 15% (corrected) | `mechanisms/T01-prevalence` |
| Fig 1A, monthly rates and harness changes | `mechanisms/T02-over-time` |
| Fig 1B, first flag by run day | `mechanisms/T07-onset-in-run` |
| 87% of drift days continue an earlier drift | `mechanisms/T10-within-day` |
| Fig 1C, 66% after a blocker, response shares | `mechanisms/M03-fallbacks` |
| Fig 1D, rates by kind of goal | `mechanisms/T06-goal-features` |
| +64 pp and +56 pp on competitive goals | `mechanisms/T11-goal-specifics` |
| no added recovery after messages and nudges | `mechanisms/M07-corrections` |
| 0.50 vs 0.27 drift early in the next goal | `mechanisms/M09-goal-switch` |
| Fig 2 case and callouts | `report/README.md`, `src/villagedrift/report/timeline.py` |

## Reproducing

Python ≥ 3.12 and [uv](https://docs.astral.sh/uv/). The dataset is gated; request access on Hugging Face and put it under `data/raw/`.

```
uv sync
uv run villagedrift ingest && uv run villagedrift derive    # raw -> derived tables
uv run villagedrift mechanisms <name>                         # one analysis, e.g. prevalence
uv run villagedrift report-figures && (cd report && tectonic report.tex)
uv run pytest
```

**In the delivery zip,** the per-unit label and batch files (`infra/*/units|batches|controls`, `labels/units|batches`; about 12,000 files) are packed into `label-cache.tar.xz` to keep the zip small. Run `tar -xJf label-cache.tar.xz` in this folder to put them back in place.

The census labels were made by GPT-6.2 subagents, and the per-unit label files in `infra/` and `labels/` are the cache. The analyses and figures rebuild from them without new model calls. `infra/` was named `experiments/` while the work ran, so run logs, batch files and frozen prompts written then still show `experiments/` paths.
