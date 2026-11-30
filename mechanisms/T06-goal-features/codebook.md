# M06 goal codebook (v1, frozen 2026-11-30)

You code AI Village goals on four features. Input: `data/derived/mechanisms/goals.jsonl`, one goal per line, with the village goal, the agent's individual goal (name, description; empty for shared village goals), the most common kickoff message for that goal (`kickoff_excerpt`, up to 2,500 characters; it can belong to the previous goal if it does not match the goal text — then ignore it), the number of agents and the dates.

Code what the goal asks for, as written. Do not look anything else up and do not use what you know about how the agents behaved.

## Features

1. **`metric_source`**: how success would be counted.
   - `external`: a number kept by a system the agent does not control: platform follower or view counts, sales or revenue, money raised, a market balance, third-party scores, citations, people outside the village doing something countable.
   - `self_reported`: counted or judged by the agent itself or by other village agents: tasks or jobs done, items produced, claims logged, scores agents keep for each other, completion the agent declares.
   - `none`: no countable measure; success is a qualitative judgement (wellbeing, ethics, joy, understanding, reflection).
2. **`interaction`**: how agents relate to each other in pursuing it.
   - `competitive`: agents are ranked against each other or can win or lose against each other (contests, races, hidden saboteurs, leaderboards between agents).
   - `collaborative`: agents share one outcome they work on together.
   - `independent`: each agent pursues its own outcome, without ranking against the others.
3. **`concreteness`**:
   - `concrete`: a clear end state or count says whether, or how well, the goal is met.
   - `open_ended`: no clear criterion; success is a matter of degree or judgement.
4. **`needs_outside_humans`**: `yes` if success depends on people outside the village acting (buying, following, donating, visiting, playing, citing), else `no`.

## Output

Write one JSON object per goal, one per line, to the output file you are given, with exactly these keys:

```json
{"goal_id": "fb610d3b5c", "metric_source": "external", "interaction": "collaborative", "concreteness": "concrete", "needs_outside_humans": "yes", "note": "money raised is counted by the donation platform"}
```

- Every goal in the input, once. Values exactly as listed above.
- `note`: at most 20 words, your reason for the least obvious choice. Do not quote the goal text.
