# AI Village: Specification Drift & Gaming

Data Scout grant project (AI Digest). We measure, across the whole AI Village dataset, how agents' working success criteria diverge from their assigned goals (drift) and when they satisfy the letter of a goal while missing its intent (gaming). Context, grant terms and motivation: `context.md`. **The authoritative project plan is `docs/PLAN.md`: read it before starting any task.** For Phase 2 mechanisms, `mechanisms/MECHANISMS.md` is the agreed plan.

The aim is trends that can be shown to be correct, plus reusable infrastructure. Cherry-picked anecdotes are not the aim.

## Hard rules

- **The report is human-written.** Claude never drafts prose for the report or the essay. It may produce figures, tables, numbers, fact lists and critique. Payment depends on the report passing Pangram as 100% human-written.
- **Every claim traces to raw record IDs.** Each finding, quote and number must resolve to a dataset record (table + id) through code. Quotes are checked automatically against the raw data.
- **No cherry-picking.** Case studies illustrate measured trends and are chosen by a stated sampling procedure, which is written down before choosing.
- **Respect the dataset terms.** The data is for research use only: no training on it, no re-identifying people, cite AI Digest / AI Village. Raw data is never committed and never goes in the delivery zip. The zip ships code plus derived outputs.

## Research standards

- **An ED doc comes before every experiment** that informs a decision, including infrastructure benchmarks and ablations (format below). Setup, the positive-result implications and the negative-result implications are written *before* running. Results and Interp are filled in after. Pre-registered sections are never edited after seeing results; changes go under **Deviations** with the reason.
- **LLM outputs are measurements and must be validated.** Every LLM classifier or extractor is scored against the hand-labelled gold set (precision, recall, Cohen's κ with CIs) before its outputs feed any trend.
- **Gold set discipline.** Labels come from Nikhil, following a written labelling guide. There is a fixed dev/test split, and prompts, thresholds and models are tuned on dev only. Test is used once per final claim.
- **Baselines and controls.** Compare against trivial baselines (keyword rules, majority class) and use negative controls (e.g. shuffled goal–agent pairs, periods with no success claims).
- **Uncertainty is always reported:** n, base rates, bootstrap CIs. Null and negative results are reported, not dropped.
- **Read the raw data.** Spot-check samples of every pipeline output by eye. Never trust an aggregate you haven't looked under.
- **Ablate the infrastructure.** Model choice, context window, screenshots on/off, tier thresholds: each design choice gets measured, not assumed.

## Engineering standards

- **Layout:** `src/villagedrift/` (package), `tests/`, `experiments/EXX-slug/` (ED doc + config + outputs), `labels/` (gold set + guide), `data/` (raw + derived, gitignored), `notebooks/` (exploration only, never the source of truth).
- **Tooling:** Python 3.11+, `uv`, `ruff`, `pytest`, type hints. DuckDB/Parquet for data.
- **Raw data is immutable.** Derived tables are built by deterministic scripts. Every run records the dataset revision (HF commit SHA) and the code commit.
- **LLM calls:**
  - pinned model IDs
  - prompts are versioned files, not inline strings
  - responses are cached on disk, keyed by a hash of (model, prompt, params)
  - temperature/seed are recorded
  - per-run cost is logged
  - structured outputs are validated with a schema
- **Tests:** parsers, joins and timeline alignment have unit tests on small fixtures. Pipeline stages are idempotent and can be resumed.
- **One branch per plan stage.**
  1. Branch from the latest `main` (e.g. `feat/data-layer`, then `feat/screen-hillclimb` once that's merged).
  2. Build it with tests: unit tests on small fixtures, plus smoke tests on the real derived data.
  3. Open a PR to `main` that says what was built, how it was verified, and any decisions or deviations.
  4. Merge only when CI (ruff + pytest) is green.
  5. The next stage branches from the updated `main`.
- **Code quality:**
  - readable and typed, with small functions and clear names;
  - no anti-patterns: no copy-paste duplication, no swallowed exceptions, no magic constants without a name or a comment;
  - no dead code.
- **Small commits** with clear messages. No secrets in git.
- **No slop.** Docs and code comments are short and specific. Don't add a section unless it carries information.

## ED doc format

One per experiment at `experiments/EXX-slug/README.md`, copied from `experiments/TEMPLATE.md`. The sections are:

1. Question
2. Setup
3. Positive result → implications
4. Negative result → implications
5. Results
6. Interp
7. Deviations

Use plain bullets, keep it short, and add figures where they help. Sections 1–4 are frozen before running.
