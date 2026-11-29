# E08: Episode merge rule (which E07 sightings are one continuing divergence)

Status: **withdrawn 2026-11-28, never judged** (Deviations)   ·   sections 1–4 frozen 2026-11-25   ·   Data rev: 57595f73   ·   Code: `feat/episode-merge` (from `feat/census-run` @ 8b60dc47); each run records its SHA

## Question
- Does the episode merge rule that `census build-db` inherited from E06 join an agent's flagged days into episodes the way a human would, and which rule should build the E07 instance database?

## Setup
- **Why now.** The rule (`census/instances.py`) joins a sighting to the previous one when they share agent, goal key and finding kind, are at most `MAX_GAP_DAYS` = 3 days apart, **and** their `working_spec` texts have token Jaccard ≥ `MIN_JACCARD` = 0.2. The threshold was never measured. On the E07 labels (Sol + re-check positives, 2,549 units, 2,888 sightings), 2,175 consecutive pairs pass the agent/goal/kind/gap test. The Jaccard test splits 1,637 of them (median Jaccard 0.12), which leaves 2,350 episodes, 2,021 of them single-day. Without the text test there are 713. Sol writes each day's working spec from scratch, so a paraphrase of the same divergence may share few tokens. Found while checking `results/funnel.json`, whose episode counts came from the stale E06 database (Deviation in E07).
- **Pairs.** All consecutive sightings in (agent, goal key, kind, day) order that pass the gap test: the only pairs whose join the text test decides. Episode count under a threshold t = sightings − pairs with Jaccard ≥ t.
- **Sample.** Four Jaccard bins, with edges at the candidate thresholds: [0, 0.05), [0.05, 0.10), [0.10, 0.20), [0.20, 1]. 20 pairs per bin (all of a bin if it has fewer), first in sha256("e08-merge:" + unit_a + "|" + unit_b + "|" + kind) order, 80 pairs in all. Weight per pair = bin size / bin sample.
- **Commands.** `villagedrift census --exp experiments/E07-census-run merge-pairs --out experiments/E08-episode-merge` writes `pairs.json`, `sample.json` and the packet (`tools/merge-packet/packet.html`, outside git: it holds raw excerpts). `census merge-eval --out experiments/E08-episode-merge` scores `judgments.json` into `results.json`.
- **Judging.** Nikhil, in the HTML packet. Pairs are shown in hash order, with no Jaccard and no bin. Each shows the assigned goal and, for both days, Sol's description, working spec and onset excerpt. The question: "Is the second day the same divergence continuing from the first?" Answers: `same`, `different`, `unsure`.
- **Rules compared.** Jaccard threshold t ∈ {0 (no text test), 0.05, 0.10, 0.20 (current)}. A rule predicts `same` when Jaccard ≥ t.
- **Metric.** Weighted accuracy of each rule against the judgments, `unsure` excluded, with a 95% percentile bootstrap that resamples pairs within bins (2,000 reps, seed 13). Also reported: the weighted share judged `same` per bin, the `unsure` count, and the episode count under each rule.
- **Decision rule.** Adopt the t with the highest weighted accuracy (ties keep the current 0.20), set `MIN_JACCARD` to it (t = 0 removes the text test), and rebuild the database with `census build-db`.
- **Scope.** Only how sightings group into episodes. Unit labels, the pilot gate, the controls and the sealed test split are untouched; episode merging plays no part in any unit-level metric.

## Positive result → implications
- Would see: the chosen rule has weighted accuracy ≥ 0.80, with at most a quarter of pairs `unsure`.
- Means: build-db uses that rule; E07 reports episodes (count, duration) under it, with this accuracy beside them.

## Negative result → implications
- Would see: no rule reaches 0.80, or more than a quarter of pairs are `unsure`.
- Means: working-spec token overlap cannot tell continuation from a new divergence. E07 reports agent-day counts as primary and the episode count only as the range from t = 0.20 to t = 0. No episode-duration claims. A better continuation test is follow-up work.

<!-- Everything above is frozen before running. -->

## Results
- Not run: no pair was judged.

## Interp
- None.

## Deviations
- **Withdrawn before judging (Nikhil, 2026-11-28).** Asking whether two day-level working specs are "the same divergence" is not well defined, and the merge unit it would fix (two free parameters: the 3-day gap and the Jaccard threshold) is not anchored in the data. Multi-day drift is measured instead over goal runs (one agent's consecutive days under one assigned goal: onset, burden, persistence, streaks, recovery), with each finding's onset placed in a session (`census/trajectories.py`, PLAN §units of analysis). The merge code, `merge-pairs`/`merge-eval`, `pairs.json` and `sample.json` were removed; they stay in git history (`feat/episode-merge`, merged at e7f416ac).
