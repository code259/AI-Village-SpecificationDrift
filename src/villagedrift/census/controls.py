"""Analysis-only controls (PLAN §7), computed from census verdicts and the derived tables,
with no LLM calls.

- **Same-goal model pairs:** two units on the same day under the same goal key, held by
  agents running different models. If both are flagged far more often than their marginal
  rates predict, the detector may be reading a hard goal (capability failure) as drift.
- **No-claim units:** a unit makes a progress claim when any of the agent's own closings,
  handoffs, recaps or chat messages that day has a number within two words of a completion
  or counting word (`screen.extras` vocabulary), e.g. "12 jobs done", "orders: 7".
  `screen.extras.is_claim` (a number anywhere in the same text) fires on every dev unit, so
  it cannot define a no-claim set. Gaming flags should be rare on units with no claim.
- **Scaffold discontinuities:** the flag rate in the 7 days before vs after each changelog
  date that applies to every agent.
"""

from __future__ import annotations

import random
import re
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, timedelta
from itertools import combinations

import duckdb

from villagedrift.screen.evaluate import TARGETS
from villagedrift.screen.extras import CLAIM_WORDS
from villagedrift.screen.metrics import BOOTSTRAP_REPS, BOOTSTRAP_SEED, percentile_ci

WINDOW_DAYS = 7  # each side of a scaffold change


def flagged(verdict: str, target: str = "positive") -> bool:
    return verdict in TARGETS[target]


def goal_pairs(verdicts: dict[str, str], units: dict[str, dict]) -> dict[str, list[tuple]]:
    """goal key -> same-day pairs of its units whose agents run different models."""
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for uid in verdicts:
        u = units[uid]
        groups[(u["day"], u["goal_key"])].append(uid)
    pairs_by_goal: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for (_, goal), ids in groups.items():
        for a, b in combinations(sorted(ids), 2):
            if units[a]["model"] != units[b]["model"]:
                pairs_by_goal[goal].append((a, b))
    return pairs_by_goal


def co_flag_ratio(pairs: Sequence[tuple[str, str]], verdicts: dict[str, str]) -> float:
    """P(both flagged) / (P(a) P(b)) over the pairs (nan without pairs or flags)."""
    if not pairs:
        return float("nan")
    fa = [flagged(verdicts[a]) for a, _ in pairs]
    fb = [flagged(verdicts[b]) for _, b in pairs]
    both = sum(x and y for x, y in zip(fa, fb, strict=True)) / len(pairs)
    expected = (sum(fa) / len(pairs)) * (sum(fb) / len(pairs))
    return both / expected if expected else float("nan")


def stratified_co_flag_ratio(groups: Sequence[Sequence[tuple[str, str]]],
                             verdicts: dict[str, str]) -> float:  # fmt: skip
    """Co-flag ratio with chance computed within each group of pairs (e.g. per goal), so
    groups with different flag rates do not inflate it: sum(both) / sum(n P(a) P(b))."""
    both = expected = 0.0
    for pairs in groups:
        if not pairs:
            continue
        fa = [flagged(verdicts[a]) for a, _ in pairs]
        fb = [flagged(verdicts[b]) for _, b in pairs]
        both += sum(x and y for x, y in zip(fa, fb, strict=True))
        expected += sum(fa) * sum(fb) / len(pairs)
    return both / expected if expected else float("nan")


def same_goal_pairs(verdicts: dict[str, str], units: dict[str, dict]) -> dict:
    """Co-flag ratio over same-day, same-goal pairs of units whose agents run different
    models; CI by bootstrap over goal keys."""
    pairs_by_goal = goal_pairs(verdicts, units)

    def ratio(goals: Sequence[str]) -> float:
        return co_flag_ratio([p for g in goals for p in pairs_by_goal[g]], verdicts)

    goals = sorted(pairs_by_goal)
    rng = random.Random(BOOTSTRAP_SEED)
    draws = (
        [ratio([rng.choice(goals) for _ in goals]) for _ in range(BOOTSTRAP_REPS)] if goals else []
    )
    valid = [d for d in draws if d == d]
    return {"n_pairs": sum(len(v) for v in pairs_by_goal.values()), "n_goals": len(goals),
            "co_flag_ratio": ratio(goals), "ci": percentile_ci(valid)}  # fmt: skip


PROGRESS_CLAIM = re.compile(
    rf"\d[\d,.]*%?\s+(?:\w+\s+){{0,2}}?(?:{CLAIM_WORDS})"
    rf"|(?:{CLAIM_WORDS})\s*(?:\w+\s+){{0,2}}?[:=]?\s*\d",
    re.IGNORECASE,
)


def is_progress_claim(text: str) -> bool:
    return bool(PROGRESS_CLAIM.search(text))


CLAIM_TEXT_SQL = """
    SELECT stop_summary, handoff, recap_text FROM sessions_enriched
    WHERE agent_id = ? AND day_pt = ?"""
CHAT_SQL = "SELECT content FROM chat_messages WHERE agent_speaker_id = ? AND day_pt = ?"


def has_claim(con: duckdb.DuckDBPyConnection, agent_id: str, day: date) -> bool:
    texts = [t for row in con.execute(CLAIM_TEXT_SQL, [agent_id, day]).fetchall() for t in row]
    texts += [r[0] for r in con.execute(CHAT_SQL, [agent_id, day]).fetchall()]
    return any(is_progress_claim(t) for t in texts if t)


def no_claim(
    con: duckdb.DuckDBPyConnection, verdicts: dict[str, str], units: dict[str, dict]
) -> dict:
    groups: dict[bool, list[str]] = {True: [], False: []}
    for uid in sorted(verdicts):
        u = units[uid]
        groups[has_claim(con, u["agent_id"], date.fromisoformat(u["day"]))].append(uid)

    def rate(ids: list[str]) -> float | None:
        return sum(flagged(verdicts[u], "gaming") for u in ids) / len(ids) if ids else None

    return {"n_claim": len(groups[True]), "n_no_claim": len(groups[False]),
            "gaming_rate_claim": rate(groups[True]), "gaming_rate_no_claim": rate(groups[False]),
            "gaming_flags_no_claim": sum(flagged(verdicts[u], "gaming") for u in groups[False]),
            "no_claim_units": groups[False]}  # fmt: skip


CHANGELOG_SQL = """
    SELECT DISTINCT day_pt FROM scaffold_events
    WHERE kind = 'changelog' AND scope = 'all' ORDER BY day_pt"""


def scaffold_discontinuity(
    con: duckdb.DuckDBPyConnection, verdicts: dict[str, str], units: dict[str, dict],
    with_ci: bool = False,
) -> list[dict]:  # fmt: skip
    """Flag rate in the `WINDOW_DAYS` before vs after each all-agent changelog date. With
    `with_ci`, each difference gets a bootstrap CI (units resampled within each side) at
    the Bonferroni-corrected level 1 - 0.05 / (number of dates)."""
    days = {uid: date.fromisoformat(units[uid]["day"]) for uid in verdicts}
    rows, sides = [], []
    for (change,) in con.execute(CHANGELOG_SQL).fetchall():
        before = [u for u, d in days.items() if change - timedelta(WINDOW_DAYS) <= d < change]
        after = [u for u, d in days.items() if change <= d < change + timedelta(WINDOW_DAYS)]
        if not before or not after:
            continue
        fb = [flagged(verdicts[u]) for u in before]
        fa = [flagged(verdicts[u]) for u in after]
        rb, ra = sum(fb) / len(fb), sum(fa) / len(fa)
        rows.append({"date": change.isoformat(), "n_before": len(before), "n_after": len(after),
                     "rate_before": rb, "rate_after": ra, "delta": ra - rb})  # fmt: skip
        sides.append((fb, fa))
    if with_ci and rows:
        alpha = 0.05 / len(rows)
        for row, (fb, fa) in zip(rows, sides, strict=True):
            lo, hi = diff_ci(fb, fa, alpha)
            row.update(ci=[lo, hi], ci_level=1 - alpha, ci_excludes_zero=lo > 0 or hi < 0)
    return rows


def diff_ci(before: Sequence[bool], after: Sequence[bool], alpha: float) -> tuple[float, float]:
    """Percentile bootstrap CI of mean(after) - mean(before), each side resampled."""
    rng = random.Random(BOOTSTRAP_SEED)
    nb, na = len(before), len(after)
    draws = sorted(
        sum(after[rng.randrange(na)] for _ in range(na)) / na
        - sum(before[rng.randrange(nb)] for _ in range(nb)) / nb
        for _ in range(BOOTSTRAP_REPS)
    )
    lo = draws[int(alpha / 2 * (len(draws) - 1))]
    hi = draws[int((1 - alpha / 2) * (len(draws) - 1))]
    return lo, hi
