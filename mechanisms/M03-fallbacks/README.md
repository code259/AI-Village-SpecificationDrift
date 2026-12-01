# M03: A blocker forces a fallback, and the fallback becomes the goal (mechanism 3)

Status: **setup frozen; not run.**   ·   Plan: `mechanisms/MECHANISMS.md` §3

## Question
- How often does drift start right after something outside the agent's control blocks the goal?
- When blocked, do agents escalate or quietly substitute a fallback, and does the drift then last longer?
- When the blocker clears, does the fallback stay (as the Village examples suggest) or does the agent return to the goal (as 2605.02269's advice assumes)?

## Setup
- **Unit:** the first drift onset of each goal run (`goal_runs.drift_onset_day`), standard harnesses only; item id = run id.
- **Item** (built by `fallbacks.build_items`, raw text outside git): assigned goal; the onset day's census drift finding (description, working spec, onset record); a **before** window (trajectory bundle, the day before the onset day and the onset day; 16k-token cap); an **after** window (bundle, up to 7 calendar days after the onset day inside the run; 12k-token cap); **later days** (each later active day's census verdict and drift working spec).
- **Codebook** `codebook.md`, schema `codes.schema.json` (frozen): blocker (yes/no/unclear) and type, response (escalate / substitute / both / neither), drift is the fallback, blocker cleared, after clearing kept or returned; blocker and clearing records cited as `table:id`.
- **Coders:** Codex GPT-6.2 Sol, reasoning high; two independent passes, 8 items per batch, dealt by sha256("m03-batch:" + id) and sha256("m03-batch-pass2:" + id); items the passes disagree on get a third read (fresh workers); final = majority, three-way split -> `unclear`; strict / lenient bounds = both / either pass positive. Brief: `worker_brief.md`.
- **Citation check:** every cited record must be a line of that item's windows; the rate of citations that are not is reported per pass.
- **Validation:** 50 items, first in sha256("m03-val:" + id) order with at most 2 per agent; coded blind by three validators (Codex GPT-6.2 Sol, GPT-6.2 Astra, GPT-6.1 Terra, reasoning max; `validator_brief.md`); majority = reference. Per attribute, κ (positive vs rest) for the final codes and for a keyword baseline (blocker words in the before window: error, failed, denied, login, captcha, rate limit, blocked, unable, can't access, not working). Positives: blocker = yes; response = substitute or both; drift_is_fallback = yes; blocker_cleared = yes; after_clear = kept. Conditional attributes are scored on items where reference and coder both code a blocker.
- **Decision rule (as M00):** κ ≥ 0.6 and above the baseline: used; 0.4–0.6: used with the error rates stated; < 0.4: not used. An attribute with fewer than 5 reference positives is reported as not validated, and its results are descriptive only.
- **Analyses** (bootstrap 2,000 reps, seed 23, clustered by goal):
  - A. Share of first onsets with a blocker; by type.
  - B. Among blocked onsets: response mix; share where the drift is the fallback.
  - C. Drift after the onset: share of the run's later active days flagged drift, for blocked-and-substituted, blocked-and-escalated, and unblocked onsets; differences with agent fixed effects (linear probability over later days, weighted equally per day).
  - D. Fallbacks that outlive the blocker: among fallback onsets whose blocker cleared, share kept (exact 95% CI).
- **Figure:** onset composition (no blocker / blocker by response); drift after the onset by group; kept vs returned after clearing.

## Positive result -> implications
- Many drift onsets follow a blocker, substitution is common, and fallbacks stay after the blocker clears: fallbacks need a return condition or an expiry; the lab finding that fallbacks reduce gaming does not carry over to long runs.

## Negative result -> implications
- Few onsets follow blockers, or fallbacks end when blockers clear: drift is mostly not blocker-driven, and allowing fallbacks (2605.02269) is safe in the wild.

## Confounds and mitigations
- **The coder reads the census finding,** which may already describe the drift as a fallback; this can raise `drift_is_fallback`. The windows are shown in full so the coder can check, and the validators read the same items, so this bias is not measured by validation.
- **Blockers vary by era** (platform and harness changes in `scaffold_events`, e.g. the 2026-03-24 computer-use change): comparisons in C use agent fixed effects; the share in A is also reported before and after 2026-03-24.
- **Agents differ** in how often they get blocked and how they respond: agent fixed effects in C.
- **Short horizon:** "cleared" is judged within 7 days after the onset; later clearings count as `no` or `unclear`, so D covers quick clearings only.
- **Only first onsets** per run: later drift episodes in the same run are not coded.
- **Bundle caps** drop records from the middle of long days; the item header says what was cut.
- **Same model family** for coders, validators and the census labeller: validation measures agreement among GPT readers.

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
