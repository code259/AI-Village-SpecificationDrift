# Conversation log: how the plan was reached (2026-11-18 → 2026-11-21)

A consolidated record of the planning discussion between Nikhil and Claude. It explains why the plan in `docs/PLAN.md` looks the way it does. Where the two disagree, `docs/PLAN.md` is authoritative.

## 1. Kickoff and framing
- Claude read `context.md`, the grant page and the AI Digest job postings. The postings value rigorous analysis of village data, analysis tooling, and not over-deferring to coding agents.
- The task is a 1-page human-written report plus a zip of the analysis, due **2026-12-03** (4 weeks after the acceptance email of 2026-11-05). It must pass Pangram as 100% human-written, so Claude never drafts report prose. The Essay Writer follow-up grant is only considered for "strong error detection and result validation".
- **Nikhil:** infrastructure is the bottleneck. Build robust, reusable tooling that turns village data into insights, aim for trends rather than cherry-picked examples, and show research skill inside the infrastructure work too (benchmarks, ablations).
- **Claude:** agreed, but argued the hard part is the *validity of the measurement*, not parsing. A labelled eval set should come early, so it can be both the benchmark for the infrastructure and the validation of the results.

## 2. Standards
- Nikhil asked for high engineering and research standards, and in particular ED docs before experiments, modelled on his "Perplexity Baseline" ED: setup → positive-result implications → negative-result implications → results → interp.
- This produced `CLAUDE.md` (hard rules, research and engineering standards) and `experiments/TEMPLATE.md`. Sections 1–4 of an ED are frozen before running, and changes go under Deviations.

## 3. Data access and ingest
- The dataset is gated on Hugging Face (`aidigestorg/ai-village`). Access was granted. The saved HF token on the machine had expired and was replaced.
- The main village is pinned at revision `57595f73`: about 9.3 GB of compressed tables. Screenshots (252 GB) were skipped, because they are not part of the main pipeline unless a case is escalated.
- `src/villagedrift` ingests each raw table into sorted Parquet (`docs/derived_schema.md`). It normalizes every provider's output shape into thinking/text/tool_calls. Row counts match the manifest exactly, and no output shape is unrecognised.
- Nikhil asked for **lightweight** tooling, no screenshots, tools under `tools/`, and proper commits and pushes to `main`.

## 4. Viewer (a temporary tool for reading the data by hand)
- `tools/viewer` gives seeded random samples of sessions, agent-days and memory updates, with goals pinned, record IDs shown, and raw toggles.
- **Findings from reading data by hand:**
  - Some agents run near-empty "standby" consolidation loops (e.g. 615 two-turn sessions in one day).
  - Memories are huge (median 80–90k chars for some agents, up to 1.6M), and consecutive snapshots are mostly unchanged.
  - Memories contain self-written rules.
  - Thinking text is missing for many turns, unevenly by provider.
- **Nikhil's question:** why do some sessions close with a detailed recap and others with a dense "CONSOLIDATE" blob?
- **Answer, verified in the data:** a scaffolding regime change on 2026-03-24 (perma-computer-use).
  - Before it, `STOP_USING_COMPUTER.summary` held the session recap.
  - After it, the recap is appended to `agent_memories` about 10 ms before each CONSOLIDATE event. The event's `next_session_goal` is a handoff note to the next session, not a recap.
  - This is a regime boundary that every analysis must respect.

## 5. First plan, and two rejected premises
- Claude proposed a plan centred on the individual-goal era (2026-07-06 →), framed around the deadline. Nikhil pushed back: "zoom out", and remember the goals in `context.md`.
- **Nikhil's reframe (adopted):** two steps.
  - **Step 1:** find instances of spec drift and gaming at scale. This is the parsing, LLM pipeline, evaluation and error-analysis work.
  - **Step 2 (deferred):** investigate mechanisms from those instances, i.e. circumstances, trends and design lessons, which ties back to the theory of change.
  - Precision matters most, because step 2 must not build mechanisms on fake examples.
  - Nikhil also gave candidate mechanisms for later: context fading, memory self-deception, multi-agent metric gaming, and distinguishing drift from capability failure.
- **Rejected:** "the human confirms every instance". The infrastructure must carry the load. Some false positives are fine if most instances are correct.
- **Rejected:** "about 1,000 windows / one era". Scope must be substantial and longitudinal, not artificially narrowed.

## 6. Ideation round (two independent subagents)
GPT-6.2 Astra and Claude Opus 5.5 each wrote a design memo (`docs/ideation/gpt-6.2-astra.md`, `docs/ideation/claude-opus-5-5.md`). They converged on:
- screening a census of all ~6k agent-days rather than sampling;
- counting episodes, not days;
- deterministic evidence bundles with record IDs;
- a multi-tier pipeline (fast model on everything → frontier reconstruction → an independent second judge);
- fail-closed quote verification;
- probability sampling, plus running every eval item through every tier ("shadow mode") to measure per-tier and end-to-end recall.

**Kept from Opus:**
- controls (goal removed, goal swapped, same-goal model pairs, no-claim periods);
- goal checkability;
- one narrow check per false-positive type;
- AI Digest's daily summaries as an independent channel for estimating recall.

**Kept from Astra:**
- drift needs *behavioural* follow-through, not just a changed sentence;
- activity days are the union of all sources, not only sessions;
- memory diffs keep deletions;
- an abstention table.

## 7. Final corrections from Nikhil
- **No predefined taxonomy.** Instances get a free-text description plus evidence, and step 2 finds the structure. The "looks like drift but isn't" exclusions stay, because they control precision rather than categorize results.
- **Validation without 7 hours of human labelling.**
  - A frontier LLM, from a different family than the pipeline's judge, labels the eval set.
  - Nikhil approves a representative sample of its labels.
- **The cheap no-LLM pass is optional.** Jev is cheap enough (about $1–2 for the full census) to be the first screen. The cheap signals are kept only as a baseline and for stratified sampling, never as a gate.
- **Day cards were unclear.** The spec has three levels: assigned goal → session goals (chained through handoff notes after March 2026) → actions.
  - Cross-session drift (assigned goal vs the sequence of session goals) and within-session gaming (actions and claims vs the session's own goal) need different views.
  - So a bundle is a container of ordered session summaries plus prior-day context, never one blob. Which batching unit to use is tested in the pilot.
- **The eval set must be built before the pipeline.** Error analysis reads the disagreements between pipeline and eval labels.
- **Jev was researched properly.** It is a non-generative decision model: state + typed questions (noul/choice/score) → probabilities.
  - The levers are state content and format, how the decision is split into questions, wording, and thresholds. There is no fine-tuning and no few-shot field.
  - It is weakest on nuanced judgment, and its calibration claims are vendor-stated, so we measure them.
  - Decision: hill-climb Jev on the dev split, with test frozen.
- **Correction:** Claude had wrongly marked the data layer "done". Only raw-table ingest exists. The goals-in-force, session-chain and bundle layers are not built.

## Open items (as of 2026-11-21)
- API access and budget for Jev and the frontier models.
- Which Jev version to pin, and its context window (sources say 32k for 1.13 and 262k for 1.14).

## 8. Screen model and order change (2026-11-22)
- **Nikhil:** replace Jev with Liquid AI **d1.2-ultra**, which ranks above Jev on decision-model leaderboards and is cheaper and faster. It is called through OpenRouter's Decisions API.
- **New order:** hill-climb the screen on dev first, then build the small-scale pipeline around it. A **broader-sample pilot**, where Astra reviews the frozen pipeline's outputs on fresh agent-days, gates the full run.
- **Flagged:** OpenRouter lists Liquid as training on prompts, which conflicts with the dataset's no-training terms. This must be resolved before any village data is sent.
- **Same day:** d1.2-ultra was dropped over the data policy. **Baseten Bison 1** (`baseten/bison-1-20261120`) replaces it. OpenRouter lists it as ZDR with no training, it has a 32k context, costs $0.10/1M input with free output, and is Jev-compatible. The blocker is resolved.
- **Later the same day:** **Fastino GLiDE 27B** replaces Bison 1 as the screen, because it fits 64k per question so busy days aren't truncated. Bison 1 stays as the dev ablation. GLiDE retains and trains on data by default, so every call sends `store: false` and the client fails closed unless the retention header confirms it. The docs give no pinned versions, so canary re-runs are used to catch silent model updates.

## 9. After E03 (2026-11-23)
- GLiDE is frozen as `screen-v1`: OOF recall 0.78 at 60% forwarding, with gaming recall at 0.64.
- **Diagnosis:** 91% of positive labels rest on turn records that the trajectory bundle never shows. Astra fetched them; GLiDE never saw them.
- **Decision (Nikhil):** don't give up on the screen. E04 adds turn excerpts, per-session gaming scoring, earlier operator rules and earlier tallies to the state.
- **Pipeline:** a cheap generative tier with tools (GPT-6 Luna or Sol) runs as **T3 subagents**, batched at about 50 units per agent. Its model and batch size are picked on dev. Claude gives the final confirm and exclusion verdicts, because the cheap tier is the same family as the labels.
