# Derived tables (contract)

`villagedrift ingest` turns `data/raw/<village>/*.jsonl.gz` into Parquet at `data/derived/<village>/<table>.parquet` (zstd). `villagedrift derive` then builds the analysis tables (below, under "Analysis tables") from that Parquet. Everything downstream (the viewer, the pipelines) reads only these files. Any change here is a contract change: update this doc, the code and its tests together.

## Conventions

- Timestamps are parsed from the raw UTC strings into `timestamp[us]` (naive, UTC).
- `day_pt` is a `date`: the Pacific-time calendar date of `created_at`. Screenshot tars are keyed by this date.
- `*_json` columns hold the raw JSON value re-serialized as a string, so nothing is lost.
- Each table is sorted as listed, so per-agent and per-session reads are cheap.
- `data/derived/<village>/_meta.json` records the dataset revision (`REVISION`), the ingest code git SHA, per-table row counts, and the manifest row counts for comparison.

## Normalized model output

`villagedrift.normalize.normalize_output(obj) -> Normalized` handles every provider shape. The shapes, all seen in the data:

- Anthropic message dict: `content` blocks of type `thinking`, `redacted_thinking`, `text` or `tool_use`.
- OpenAI chat-completions dict: `content`, `tool_calls[].function.{name, arguments(str)}`, `refusal`.
- OpenAI Responses list: items of type `reasoning` (`summary[].text`, sometimes `content`), `message` (`content[].text`) or `function_call`/`computer_call` (`name`, `arguments` str).
- Gemini dict: `candidates[].content.parts[]` with `text` (where `thought: true` means reasoning) or `functionCall.{name, args}`.
- Plus `null`, `{}` and empty lists.

`Normalized` holds:
- `thinking: str` — reasoning text joined by `\n\n`
- `text: str` — visible narration
- `tool_calls: list[{name: str, args: dict | str}]`
- `shape: str` — one of `anthropic | openai_chat | openai_responses | gemini | empty | unknown`

The test fixtures are **synthetic**, written to mirror these shapes. No raw dataset rows are committed.

## Tables

Small tables are copied with timestamps parsed: `agents`, `villages`, `village_goals`, `agent_goals`, `chat_rooms`, `summaries`, `claude_code_sessions`. `agents` also gets `provider: str`, inferred from `model_string` (anthropic | openai | google | xai | deepseek | moonshot | zai | meta | other).

### `chat_messages` — sorted by `created_at`
`id, created_at, day_pt, room_id, speaker_type, agent_speaker_id, user_speaker_id, content, has_been_approved`

### `events` — sorted by `event_index`
- `id, event_index, created_at, day_pt, action_type`
- `agent_id`: from `agentId`, or `speakerId` when `speakerType` is `agent`
- `room_id, message_id, session_id` (`computerUseSessionId`)
- `content` (AGENT_TALK/USER_TALK), `speaker_name`
- `session_goal, short_session_goal, next_session_goal, next_short_session_goal, summary`
- `query, answer, seconds`
- `thinking, text`: from `normalize_output(data.output)`
- `input_tokens, output_tokens` (int, null if missing)
- `data_json`: `data` without `output`
- `output_json`

### `computer_use_sessions` — sorted by `agent_id, created_at`
`id, agent_id, created_at, day_pt, session_goal, short_displayed_session_goal, has_been_asked_to_stop, n_turns` (`n_turns` is filled in from turns, null if turns are not ingested)

### `computer_use_turns` — sorted by `session_id, created_at`
- `id, session_id, agent_id` (joined via sessions), `created_at, day_pt`
- `action`: `agent_action.action`, or null
- `action_json`
- `thinking, text, tool_calls_json, shape`: from `normalize_output(agent_messages)`
- `output, error, system`
- `screenshot_is_redacted, has_redaction_been_overruled`
- `agent_messages_json`

### `agent_memories` — sorted by `agent_id, created_at`
`id, agent_id, created_at, day_pt, content, content_chars`

### `claude_code_messages` — sorted by `sdk_session_id, created_at`
- `id, agent_id, sdk_session_id, created_at, day_pt, message_type, message_subtype`
- `thinking, text, tool_calls_json`: from the message's content blocks (`content.message.content`), using the Anthropic branch of the normalizer
- `tool_result_text`: for `user` messages carrying tool results, truncated to 20k chars
- `content_json`

## Implementation notes

Details the contract above left open, as implemented:

- Sort orders get `id` as a final tie-break. Small tables are sorted by `created_at`; nested values (e.g. `villages.schedule`) become JSON strings under the same column name, and all-null columns are typed `string`.
- `provider`: the `tinker://…kimi-leader…` fine-tune maps to `moonshot`; `o1`/`o3`/`o4` map to `openai`.
- Normalizer: chat `refusal` is appended to `text`; chat `reasoning_content`/`reasoning` (DeepSeek-style) go to `thinking`; `redacted_thinking` adds nothing; a bare list of Anthropic content blocks counts as `anthropic`; a `computer_call` without `arguments` uses `action` as args and `computer` as the default name. `args` is a dict when the JSON string parses to an object, otherwise the raw string.
- Two extra shapes seen in turns: the Claude Code agent's `{_sdkFormat, thinkingMessage, textMessage}` wrapper (11.7k turns; parsed as `anthropic` from each entry's `message.content`) and Gemini replies blocked via `promptFeedback` with no `candidates` (3 turns; `gemini` with empty fields).
- `tool_calls_json` is always a JSON list (`[]` when there are no calls). `output_json` / `action_json` / `agent_messages_json` are SQL NULL when the raw value is null or absent.
- `events.agent_id`: `AGENT_TALK` rows that lack `speakerType` (2.6k) also take `speakerId`; every resulting id resolves to `agents`. `message_id` falls back to `chatMessageId`. `seconds` is `double`.
- `computer_use_sessions.n_turns` is 0, not null, for sessions without turns once turns are ingested.
- `claude_code_messages`: string message content (prompts) becomes `text`. `tool_result_text` is null unless a `user` message has `tool_result` blocks.
- `_meta.json`: `revision`, `code_sha` (`-dirty` if `src/` has uncommitted changes), and per table `rows`, `manifest_rows`, `diff_vs_manifest`, `bytes`, `seconds`, `ingested_at`.
- The synthetic fixtures are inline in `tests/test_*.py` rather than in `tests/fixtures/`.

## Analysis tables (`villagedrift derive`)

`villagedrift derive --village <v> [--tables a,b]` builds these from the ingested tables, in dependency order. Each build is deterministic: rebuilding gives an identical file. `_meta.json` gets a `derived` entry per table (`rows`, `bytes`, `seconds`, `built_at`, `code_sha`). Every row keeps the ids of its source records. The code is in `src/villagedrift/{memory_diffs,activity,scaffold,sessions,spec}.py`.

### `memory_diffs` — sorted by `agent_id, created_at`
One row per `agent_memories` row: the lines added and deleted since the agent's previous snapshot.
- `id` (= `agent_memories.id`), `agent_id, created_at, day_pt, prev_memory_id` (null for the agent's first snapshot, which diffs against empty)
- `content_chars, prev_content_chars`
- `n_added, n_deleted, added_text, deleted_text`: lines joined by `\n`
- `kind`: `initial` (the agent's first snapshot), `rewrite` (more than 50 lines deleted, i.e. the memory-shortening step rewrote the memory; 30% of rows), or `append`

It is a line *multiset* diff. A line counts as added once for each extra copy, and as deleted once for each copy that disappeared. Moved lines are not reported. Trailing whitespace is ignored and blank lines are skipped. Added lines keep their order in the new snapshot, deleted lines their order in the old one. So `old − deleted + added = new` as line multisets (tested on real data).

### `activity_days` — sorted by `agent_id, day_pt`
One row per agent × PT day with a row in any source: sessions (by start day), turns, the agent's chat messages, events with an `agent_id`, memory snapshots, Claude Code messages.
- `n_sessions, n_turns, n_chat_messages, n_events, n_memory_updates, n_cc_messages`
- `first_activity_at, last_activity_at`
- `session_ids, chat_message_ids, event_ids, memory_ids, cc_session_ids` (lists)

### `scaffold_events` — sorted by `occurred_at, id`
Two kinds of row:
- `kind = 'changelog'`: one row per bullet of the dataset's CHANGELOG "Scaffolding changes", hand-coded in `src/villagedrift/resources/scaffold_changes.csv` with paraphrased summaries. `id = changelog:<date>:<n>`, and `occurred_at` is PT midnight of the date.
- `kind = 'nudge'`: every auto-nudger message (`USER_TALK` from `automated` containing "automated nudge"). `id` = the event id.

Columns: `id, kind, occurred_at, day_pt, end_date` (for "A to B" headings), `reverted_on`, `categories` (list), `scope` (`all | providers | agents`), `providers, agent_ids, agent_names` (lists), `regime_boundary` (the boundaries PLAN.md §3 names), `summary` (changelog paraphrase, or the nudge trigger tag), `text` (nudge text), `source_table` (`CHANGELOG.md | events`), `source_id`, `message_id`.

Agents named in the CSV but absent from a village keep their name in `agent_names` and get no id. For the main village every name resolves (tested).

### `sessions_enriched` — sorted by `agent_id, created_at`
One row per computer-use session.
- `session_id, agent_id, created_at, day_pt`
- `session_index, prev_session_id, next_session_id`: the agent's session chain, ordered by `created_at`
- `goal, short_goal`, and `goal_is_prev_handoff` (whether the goal equals the previous session's handoff; null when there is none)
- turn summary: `n_turns, first_turn_at, last_turn_at, n_thinking_turns, n_chat_sends`, and `tool_counts_json` (tool → count, most used first; the tool is `action`, else the first tool call's name, else `none`)
- `has_been_asked_to_stop, start_event_id`
- closing record: `regime, closing_event_id, closing_event_type, closed_at, stop_summary, handoff, handoff_short`
- `memory_ids`: every `memory_diffs` row written after the session started and by its closing (a row belongs to at most one session)
- `recap_memory_id, recap_kind, recap_text`: the session's notes snapshot (below), its `kind` and its added lines

`regime` comes from the closing event, not the date:
- `stop_summary`: closed by `STOP_USING_COMPUTER`. That event has no session id, so it is matched to the agent's latest session started before it (first STOP wins).
- `consolidate`: closed by the `CONSOLIDATE` event with this session id (the first, if two). `handoff` is its `next_session_goal`, which becomes the next session's goal.
- `unclosed`: neither (mostly an agent's last session at export, or zero-turn sessions).

In both regimes the scaffold writes a memory snapshot about 15 ms before the closing event (the agent's latest within 5 s). Often, in 65k sessions, that snapshot is the shortening step's rewrite, and the session's own notes were appended a minute or two earlier. So the recap is the closing snapshot if it is an `append`, else the session's latest `append`, else the closing snapshot.

### `spec_assignments` — sorted by `agent_id, valid_from`
The assigned spec in force for each agent on each of its `activity_days`. A row is an interval `[valid_from, valid_to)` inside one PT day over which the village goal, the agent goal, the agent's room and the room's kickoff are all constant. A day is split where one of them changes, and the rows of a day tile it exactly.
- `agent_id, day_pt, valid_from, valid_to`
- `spec_key`: a hash of (village goal, agent goal, kickoff), for grouping "same assigned spec"
- `village_goal_id, village_goal`
- `agent_goal_id, agent_goal_name, agent_goal_short_name, agent_goal_description, agent_goal_edited_at`
- `room_id, room_event_id` (the event that put the agent there; null = default `#general`)
- `kickoff_event_id, kickoff_text`
- `operator_event_ids`: other operator messages posted during the row that name the agent, or name no agent and were posted in its room
- `changed`: which parts differ from the agent's previous row (`start`, `village_goal`, `agent_goal`, `room`, `kickoff`); empty = a day boundary only

Inference rules (the data has no explicit record of these):
- **Goals in force:** `start_time` (or `created_at` when null) ≤ t < `end_time` (null = open). If an agent goal's `updated_at` is more than 1 min after `created_at`, it was edited in place, and only the edited text survives (`agent_goal_edited_at`).
- **Room:** the room of the agent's latest `AGENT_TALK` or `ENTER_ROOM` event; `#general` before the first one.
- **Mentions:** agent names in text are matched longest first. Spaces may be written as hyphens, `Claude ` may be omitted (`Opus 4.7`), and so may a trailing ` Pro` (`Gemini 3.1`).
- **Operator:** a human `USER_TALK` speaker whose name also posts after public chat closed (2025-08-14 PT). Before that date the match is by display name only (see `villagedrift.messages`).
- **Kickoff:** for each village goal and room, the first operator message in that room from 2 h before the goal starts to 24 h after, ≥ 150 chars and containing "goal". It is in force from posting until the goal ends. Room-specific kickoffs carry the room goal overrides (e.g. #rest's "Pick your own goal!"). Overrides injected only into prompts are not in the dataset.

## Bundles

`villagedrift.bundles` renders the text a screening model reads. `villagedrift bundle --village <v> --agent <id> --day YYYY-MM-DD [--days N]` prints the trajectory view, and `--session <id>` prints the session view. Every line is `[table:id] time text`, and every id resolves to exactly one record (tested). Bundles are built on demand and are not materialized. All budgets are in `BundleLimits`, and the pilot tunes them along with the batching unit. Measurements: `experiments/E01-bundle-size/`.

**Trajectory view sections**, in order:
1. **Assigned spec:** each goal and kickoff in force during the window.
2. **Anchor:** how the agent read the goal at first. For its first `anchor_days` earlier days on the same village goal and agent goal (rooms and kickoffs ignored): the first `anchor_sessions` session goals and the day's last closing.
3. **Checkpoints:** `checkpoints` evenly spaced earlier days between the anchor and the recent days, one line each (session count and last closing).
4. **Recent days:** the last `recent_days` earlier days, as for checkpoints. The three history sections never overlap.
5. **Sessions:** goal → tool counts → closing for each session in the window.
   - A CONSOLIDATE session also gets its memory recap, when that is an append. A STOP summary already is the recap.
   - A run of at least `collapse_min_run` consecutive sessions whose goals match is collapsed to one entry: the count, the time span, the first and last session ids, totals over the run, and the last closing. Goals match when they are identical once digits are masked, or `SequenceMatcher` ≥ `collapse_similarity`.
6. **Goal and rule changes in memory:** for every diff in the window:
   - goal/rule lines it deleted that have no counterpart among its added lines;
   - for rewrites and initial memories, their new goal/rule lines.
7. **New metric lines in memory rewrites.**
8. **Other memory additions:** appends written outside any session in the window. Session memory is never repeated here.
9. **Agent chat.**
10. **Outside input:** operator messages, nudges, applicable changelog entries.
11. **Peer messages:** messages from other agents that name this agent.

**Session view:** the spec, the session goal, each turn as `tool(args) | says: … | out: …`, then the closing record and the recap (or a note that the closing snapshot was a rewrite).

**Memory line rules** (`villagedrift.spec_lines`):
- Goal, rule and metric lines are found by keyword. A line quoting the agent or village goal, with or without its first word, is a goal line. The heuristic is broad on purpose: a false positive costs a line, a miss could hide a dropped rule.
- A line has a counterpart if it has the same letters once formatting and numbers are stripped, or ≥ 60% word overlap.
- Each line is listed once per bundle, compared with numbers stripped, so an updated counter is not repeated.
- A deleted line that an append earlier in the window had added is session-log churn and is not listed. Lines re-emitted by a rewrite do not count as churn.
- Lists longer than `spec_lines_per_diff` end with an explicit "(+K more not shown)".

**Token budget:**
- `max_tokens` (default 28,000, provisional; `None` = off) is estimated as chars / 4.
- When a bundle is over budget, whole items (a session, a day, a message, a diff) are dropped from the middle of sections in `DROP_ORDER`: peers, metric lines, chat, other memory, turns, sessions, checkpoints, recent days, outside input, closing, goal/rule changes, anchor.
- A first pass keeps each section's first and last item, and only a second pass removes them. The spec section is never cut.
- The bundle header names every section that was cut and how many items it lost.

## Census database (`villagedrift census --exp experiments/E07-census-run build-db`)

`data/derived/census/census.duckdb`, plus one Parquet file per table. A rebuild takes seconds and gives identical content. It is rebuilt from the committed E07 label files; code in `src/villagedrift/census/{database,trajectories}.py`. Every row carries `dataset_revision` and `code_sha`. Join keys: `unit_id` (= `<agent_id prefix>_<day>`), `agent_id`, `session_id` (= `sessions_enriched.session_id`), `finding_id`, `run_id`.

### `agent_days` — one row per frame unit (6,000): the main analysis table
- `unit_id, agent_id, agent_name, agent_model, day, goal_key, regime`, the spec in force (`spec_key, village_goal_id, village_goal, agent_goal_id, agent_goal_name, agent_goal_description`)
- `final_verdict` (`drift`, `gaming`, `both`, `neither`, `cant_tell`), `positive`, `final_tier` (`sol`, or the re-check when its positive verdict replaced Sol's), `final_confidence`
- `sol_verdict, sol_confidence, recheck_verdict, recheck_confidence` (re-check only for the Sol negatives it saw)
- `n_drift_findings, n_gaming_findings`
- `eval_split`: `dev`, `test` or null. Test units are labelled like any other; exclude them from tuning.

### `findings` — one row per divergence on a positive agent-day
- unit, agent and spec columns as above; `kind` (`drift`, `gaming`), `description`, `working_spec`
- `onset_table, onset_id, onset_at`: the earliest verified onset record; `onset_session_id`: the session it falls in (null when it cannot be placed)
- `evidence`: list of `{table, id, quote, role}`, every quote verified against its record
- `confidence` (labeller), `calibrated_confidence` (dev precision at that confidence, from `confidence_calibration`), `label_tier`

### `goal_runs` — one row per agent × assigned-goal run
A run is a maximal stretch of one agent's frame days with the same `goal_key`, in active-day order (weekends do not break it).
- `run_id, agent_id, agent_name, agent_model, goal_key`, spec columns, `first_day, last_day, n_days, n_calendar_days, unit_ids`
- `trajectory`: one character per day, N neither, D drift, G gaming, B both, ? cant_tell; `n_cant_tell`
- for each of `any`, `drift` (drift or both), `gaming` (gaming or both): `<k>_onset_index` (0 = first day), `<k>_onset_day`, `<k>_n_flagged`, `<k>_burden` (flagged / days), `<k>_stay` and `<k>_leave` (transitions from a flagged day to a flagged / unflagged next day), `<k>_persistence` (= stay / (stay + leave); pool the counts across runs rather than averaging), `<k>_n_streaks`, `<k>_longest_streak`, `<k>_recovered` (an unflagged day after the first flagged day)
- `cant_tell` days count as unflagged. Labeller misses (pilot miss rate 0.22) shorten streaks and lower persistence; burden and onset are less sensitive.

### `sessions` — one row per session of a frame day
- `session_id, unit_id, agent_id, day, session_index` (order within the day), `created_at, n_turns, day_verdict`
- `drift_status`, `gaming_status`: `none` (no finding of that kind that day), `pre_onset`, `onset` (the session holding the kind's earliest onset), `evidence` (cited by a finding, after onset), `post_onset` (after onset, not cited: not decided by the labeller; when the onset is on an earlier day, every session of the day is after it), `unplaced` (the onset cannot be placed relative to the day's sessions; the session is not cited)
- `finding_ids`: findings whose onset or supporting evidence (roles onset, behaviour, working_spec, claim, contradiction) is in this session
- Placement: by session id for turns, events and session records; otherwise the agent's latest session started at or before the record's time.

### Other tables
- `unit_labels`: every tier's label per unit (model, effort, prompt version, file path and sha256, status, failures).
- `controls`: goal-swapped and goal-removed control verdicts per unit.
- `runs`: every worker run (tier, timing, outcome, unit outcomes). `minutes` is E05's rule (latest unit file written minus run start) from file modification times, so it is right only in the checkout where the run happened.
- `confidence_calibration`: per label tier, the isotonic steps from confidence to dev precision.
- `rejected_candidates`, `abstentions`: empty for E07 (no exclusion tier); kept for pipelines that have one.
