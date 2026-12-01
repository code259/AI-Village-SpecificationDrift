# M03: A blocker forces a fallback, and the fallback becomes the goal (mechanism 3)

Status: **done.** Setup, codebook and briefs frozen in `dc65f147` before building or coding   ·   Plan: `mechanisms/MECHANISMS.md` §3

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
![Blockers and fallbacks](fig.png)

### Coding reliability
- 274 first drift onsets (goal runs with drift, standard harnesses). Passes 1 and 2 disagreed on at least one attribute for 97 items, which got a third read. Pass 1 vs pass 2 κ: after_clear 0.65, blocker 0.84, blocker_cleared 0.86, drift_is_fallback 0.83, response 0.81.
- Cited records: 604 citations over the three passes; 1 not found in its item's windows.

### Validation (50 items, three GPT validators, majority reference)
| attribute | n | reference positives | κ final codes | κ pass 1 | κ keyword baseline | validator–validator κ (A-B, A-C, B-C) | frozen rule |
|---|---|---|---|---|---|---|---|
| blocker | 50 | 32 | 0.69 [0.45, 0.87] | 0.65 | 0.06 | 0.78, 0.67, 0.53 | used |
| response = substitute/both | 29 | 12 | 0.79 [0.52, 1.00] | 0.85 | – | 0.49, 0.69, 0.43 | used |
| drift is the fallback | 29 | 10 | 0.79 [0.52, 1.00] | 0.77 | – | 0.60, 0.75, 0.70 | used |
| blocker cleared | 29 | 11 | 0.86 [0.64, 1.00] | 0.93 | – | 0.73, 0.83, 0.59 | used |
| kept after clearing | 29 | 2 | 0.63 [0.00, 1.00] | 0.78 | – | 0.64, 0.46, 0.34 | not validated (descriptive only) |

- Conditional attributes are scored on the 29 items where both reference and coder code a blocker.

### A. How often a blocker comes first
- **Blocker before the onset:** 0.66 [0.58, 0.74] of first drift onsets (strict–lenient 0.63–0.70; n = 274); blocker unclear: 3.
- By period: before 2026-03-24 108/130 = 0.83; from 2026-03-24 73/144 = 0.51.
- Type (181 blocked onsets): tool or platform 112, access 46, other 10, external party 7, unclear 6.

### B. Response
- Blocked onsets: substitute 49, escalate and substitute 22, escalate only 40, neither 63, unclear 7.
- The drift is the fallback adopted because of the blocker in 60 of 181 blocked onsets (no 113, unclear 8).

### C. Drift after the onset (share of the run's later active days flagged drift)
| group | onsets | later days | share drifting | vs no blocker, same agent |
|---|---|---|---|---|
| Blocked, substituted (incl. both) | 71 | 720 | 0.51 [0.34, 0.66] | -3 pp [-23, +19] |
| Blocked, escalated only | 40 | 486 | 0.72 [0.49, 0.86] | -1 pp [-31, +27] |
| No blocker | 90 | 1280 | 0.58 [0.45, 0.72] | – |

### D. After the blocker cleared
- Blocker cleared within 7 days: 65 of 181 blocked onsets (no 48, unclear 68).
- Fallback onsets whose blocker cleared: kept the fallback 10, returned to the goal 7 (share kept 0.59, exact 95% CI [0.33, 0.82]). Not validated (2 reference positives): descriptive only.

## Interp
- Most drift starts right after something outside the agent's control blocked the goal: about two thirds of first onsets (0.66), mostly tool or platform failures and missing access. The share was higher before the 2026-03-24 computer-use change (0.83) than after (0.51), so harness reliability is part of the story.
- A blocked agent substituted other work in about 40% of cases, escalated only in about 20%, and did neither in about a third. In a third of blocked onsets the drift itself is the fallback.
- How the agent responds does not change how long drift lasts: within agent, substituted and escalated onsets are followed by as much later drift as onsets with no blocker (−3 and −1 pp, wide CIs).
- Whether fallbacks outlive their blockers is not settled here: of 17 cases where the blocker visibly cleared within a week, 10 kept the fallback and 7 returned, and this code did not pass validation (too few cases). The plan's example (a chess game counted as an "analytical victory" after play resumed) is among the kept cases.

## Deviations
- **Batches re-split after refusals (2026-11-30/12-01, during coding, before any analysis).** OpenAI's cyber-safety filter refused some batches (`fa1af1ad8749091f` twice, then pass-1 batch 12 and pass-2 batch 14), and a provider outage failed every run in flight; outages were rerun unchanged. Refused items, and the items with the most security vocabulary in their windows (agents discussing exploits, injection and payloads while working on goals; at least 150 matches of a fixed term list) in batches not yet run, were moved to single-item batches (pass 1: 35–38; pass 2: 35–41). Items are unchanged; only which worker reads which item differs. The two passes stay independent.
- **Pass-3 batch 09 split (2026-12-01).** Refused by the same filter; its 8 items were split into single-item batches 13–20. A first split written with the shell corrupted the item text, so those inputs were regenerated in Python, the outputs from the corrupted inputs were deleted before any analysis, and all 8 were recoded.

