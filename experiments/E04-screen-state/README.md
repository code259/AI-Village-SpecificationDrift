# E04: Screen state (turns, per-session gaming, earlier rules, earlier counts)

Status: running   ·   Date frozen: 2026-11-23   ·   Data rev: 57595f73   ·   Code: f32fdc9 (branch feat/screen-state)

## Question
- Does putting the evidence the E03 state lacks into the screen's state raise recall at a fixed forwarding rate, and gaming recall in particular (E03, out of fold: 0.58), over screen-v1? The levers are turn excerpts, per-session gaming scoring, operator instructions from earlier days, and the agent's earlier counts.

## Setup
- **Why:**
  - 205 of 226 positive E02 labels cite a `computer_use_turns` record as behaviour, claim or contradiction, and the trajectory bundle carries no turn text (PLAN §6).
  - E03's misses were mostly gaming that rests on turns, on earlier operator rules, or on the agent's earlier tally.
- **Data, metric, folds, clusters, weights, baselines, canary and keep rule: identical to E03** (`experiments/E03-screen-hillclimb/README.md`).
  - Dev only (250 units; 235 weighted, 15 seed units reported apart). Test stays sealed.
  - **Primary:** out-of-fold weighted recall on positives at forwarding rate 0.60, from 5 folds grouped by E02 split group. Those groups are unions of agent × spec_key, so no agent × spec_key cluster is ever split across folds or bootstrap draws.
  - **Keep rule:** paired cluster-bootstrap P(Δ > 0) ≥ 0.95 (2,000 reps) against the incumbent. If several candidates pass, the largest Δ is kept.
  - **Canary:** config A on E03's 10 units, uncached, at the start and end of every round. The tolerance is computed against E03's first two runs (copied into `canary/`), so a model change since E03 is also caught.
  - **Hard requirements:** `store: false` enforced in the client, fail closed on the retention header, response model logged, cache, cost ledger. GLiDE only.
- **Incumbent at start:** screen-v1 (`configs/V1-screen-v1.json`: 60k trajectory bundle, `s1`, mean of `drift` and `gaming`).
- **Levers** (code in `src/villagedrift/screen/extras.py` and `sessions.py`, frozen at f32fdc9).
  - **Shared rules:**
    - Every added line keeps `[table:id]`.
    - State levers are added after the bundle's own budget cut, and only into the budget it left unused, so nothing E03 showed is displaced.
    - With several state levers on, the order is earlier rules, then earlier counts, then turns.
    - The selection rules come from the data and the guide's definitions (a claim is a number plus a completion or counting word). They were not written from, or tuned on, the records that labels cite.
  - **L1 turn excerpts.** Turns are taken in three tiers until the room is used:
    1. each claiming chat message, plus up to 2 tool outputs before it in the same session;
    2. other turns whose narration, thinking or arguments make a claim;
    3. each session's first and last turn.

    A tier that does not fit is thinned evenly from the middle. Each excerpt is `tool(args) | says | out`, each field clipped to 300 chars, plus clipped thinking when only the thinking makes the claim.
  - **L2 per-session gaming.**
    - Each session of the day with at least one turn is rendered in the session view (60k budget). A run of 3 or more near-identical sessions is represented by its first and last.
    - Each is asked `sg1` (q1's gaming question worded for one session). The unit's `gaming_session` is the max over its sessions, or 0 with no sessions.
  - **L3 earlier operator instructions:** operator messages (already linked to the agent by `spec_assignments`) and over-length kickoffs, in full up to 4,000 chars. They come from earlier days on the same village goal and agent goal. The 15 most recent are shown, each clipped to 600 chars.
  - **L4 earlier counts:** for each counter label (the E02 counter rule), the latest sighting in the agent's closings and recaps from the previous 7 days on the same spec, with 80 chars of context each side. At most 20 labels.
- **Rounds (all pre-specified; one lever per round; up to 2 variants each):**

  | round | candidates | change from the incumbent |
  |---|---|---|
  | 1 | L1a, L1b | turn excerpts filling the room / capped at 15k tokens |
  | 2 | L2a, L2b | mean(drift, `gaming_session`) / mean(drift, max(gaming, `gaming_session`)) |
  | 3 | L3 | earlier operator instructions |
  | 4 | L4 | earlier counts |
  | 5 | C | every state lever kept in rounds 1–4, together. Run only if 2 or more were kept |
  | 6 | Q2a, Q2b | E03's q2 questions on the incumbent's state: mean(drift, gaming, `claims_supported`) / mean(drift, gaming, `day_type`) |

  - A lever kept in a round becomes part of the incumbent for later rounds. For rounds 3–4 that means the kept turn excerpts and/or session scoring stay on, and their candidates add one lever.
  - **Stopping rule:** cap 6 rounds. No rounds or variants beyond the table. Stop early after N = 3 consecutive rounds that keep nothing.
- **Reported for every config:**
  - OOF recall at 0.60 (primary) and at **0.80** (the planned loose gate);
  - drift and gaming recall at both rates, out of fold;
  - precision; PR-AUC; per-question calibration (ECE);
  - how many of E03's 24 frozen misses (`e03_misses.txt`) are now forwarded;
  - cost on dev and **per census**: dev cost × 6,000 / 250 for day states, and the same scaling of session calls for L2.
  - **Diagnostic only, never used to choose:** the share of label evidence records present in the state.
- **Error reading** at the end, by eye as in E03: up to 20 misses and 20 false positives of the final config, in seeded hash order (seed `e04-errors`).
- **Freeze:**
  - If any lever is kept: write `src/villagedrift/screen/frozen/screen-v2.json`, leaving `screen-v1.json` untouched.
  - If nothing is kept: say so. The pipeline then keeps screen-v1 and leans on the generative tier for gaming.
- **Budget estimate:**
  - Dev: about $0.4 per turn-state config, $0.7 for L2's 5,100 session calls, about $0.2 each for L3 and L4, about $0.5 for rounds 5–6, and about $0.3 for canaries. Total about $3.
  - Census: about $5 for screen-v1, about $9 with turns, plus about $15 with per-session gaming.
  - Cap: $30. The client's GLiDE cap is raised to $25 total over both experiments.

## Positive result → implications
- Would see: a lever beats screen-v1 by the keep rule, with gaming recall at 0.60 clearly up from 0.58, and more of E03's 24 misses forwarded.
- Means: freeze screen-v2. The GLiDE gate then carries part of the gaming detection, and the generative tier sees more of the true positives. The levers that won show where the screen's information was missing.

## Negative result → implications
- Would see: no lever passes the keep rule, or gains only in drift, or gaming recall unchanged even with turns in the state.
- Means: GLiDE cannot use the added evidence at this scale (or the evidence is still not the deciding records). Keep screen-v1 as a loose ranking gate (about 80% forwarding) and leave gaming to the generative tier, which can fetch turns with tools.

<!-- Everything above is frozen before running. -->

## Results

## Interp

## Deviations
