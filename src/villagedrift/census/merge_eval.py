"""E08: the episode merge rule against Nikhil's judgments of consecutive sightings.

A pair is two consecutive sightings that pass `instances.within_gap`, so only the working-spec
Jaccard test decides whether they join. Pairs are sampled per Jaccard bin (edges at the
candidate thresholds), judged blind in an HTML packet (`same`, `different`, `unsure`), and
each threshold's weighted accuracy is scored with a bootstrap that resamples within bins.
"""

from __future__ import annotations

import hashlib
import json
import random
from collections import Counter, defaultdict

from villagedrift.census.instances import Sighting, gap_pairs, spec_jaccard
from villagedrift.evalset.approval import _esc, _evidence_list, _resource

THRESHOLDS = (0.0, 0.05, 0.10, 0.20)  # candidate MIN_JACCARD values; also the bin edges
CURRENT = 0.20
PER_BIN = 20
SALT = "e08-merge:"
DECISIONS = ("same", "different", "unsure")
BOOTSTRAP_REPS = 2000
BOOTSTRAP_SEED = 13


def bin_of(j: float) -> float:
    """The bin's lower edge: the largest threshold not above j."""
    return max(t for t in THRESHOLDS if t <= j)


def pair_id(a: Sighting, b: Sighting) -> str:
    return f"{a.unit_id}|{b.unit_id}|{a.kind}"


def pair_rows(sightings: list[Sighting]) -> list[dict]:
    rows = []
    for a, b in gap_pairs(sightings):
        j = spec_jaccard(a, b)
        rows.append({"pair_id": pair_id(a, b), "agent_id": a.agent_id, "goal_key": a.goal_key,
                     "kind": a.kind, "unit_a": a.unit_id, "unit_b": b.unit_id,
                     "day_a": a.day.isoformat(), "day_b": b.day.isoformat(),
                     "jaccard": round(j, 6), "bin": bin_of(j)})  # fmt: skip
    return rows


def _hash(pid: str) -> str:
    return hashlib.sha256((SALT + pid).encode()).hexdigest()


def sample_pairs(rows: list[dict], per_bin: int = PER_BIN) -> list[dict]:
    """`per_bin` pairs per bin, first in hash order, each weighted by bin size / bin sample;
    returned in hash order, which is also the packet order."""
    by_bin: dict[float, list[dict]] = defaultdict(list)
    for r in rows:
        by_bin[r["bin"]].append(r)
    out = []
    for members in by_bin.values():
        chosen = sorted(members, key=lambda r: _hash(r["pair_id"]))[:per_bin]
        out += [{**r, "bin_size": len(members), "weight": len(members) / len(chosen)}
                for r in chosen]  # fmt: skip
    return sorted(out, key=lambda r: _hash(r["pair_id"]))


def episode_counts(n_sightings: int, rows: list[dict]) -> dict[str, int]:
    """Episodes under each threshold: every pair that reaches it removes one episode."""
    return {str(t): n_sightings - sum(r["jaccard"] >= t for r in rows) for t in THRESHOLDS}


def _accuracy(items: list[dict], decisions: dict[str, str], t: float) -> float | None:
    num = den = 0.0
    for it in items:
        d = decisions.get(it["pair_id"])
        if d not in ("same", "different"):
            continue
        den += it["weight"]
        num += it["weight"] * ((it["jaccard"] >= t) == (d == "same"))
    return num / den if den else None


def _same_share(items: list[dict], decisions: dict[str, str]) -> float | None:
    decided = [it for it in items if decisions.get(it["pair_id"]) in ("same", "different")]
    if not decided:
        return None
    return sum(decisions[it["pair_id"]] == "same" for it in decided) / len(decided)


def score(sample: list[dict], decisions: dict[str, str]) -> dict:
    """Weighted accuracy per threshold with bootstrap CIs, the chosen threshold, and the
    share judged `same` per bin."""
    by_bin: dict[float, list[dict]] = defaultdict(list)
    for it in sample:
        by_bin[it["bin"]].append(it)
    rng = random.Random(BOOTSTRAP_SEED)
    reps: dict[float, list[float]] = defaultdict(list)
    for _ in range(BOOTSTRAP_REPS):
        draw = [x for members in by_bin.values() for x in rng.choices(members, k=len(members))]
        for t in THRESHOLDS:
            if (a := _accuracy(draw, decisions, t)) is not None:
                reps[t].append(a)
    rules = {}
    for t in THRESHOLDS:
        s = sorted(reps[t])
        ci = [s[int(0.025 * (len(s) - 1))], s[int(0.975 * (len(s) - 1))]] if s else None
        rules[str(t)] = {"accuracy": _accuracy(sample, decisions, t), "ci": ci}
    scored = {t: rules[str(t)]["accuracy"] for t in THRESHOLDS}
    best = max(THRESHOLDS, key=lambda t: (scored[t] or 0.0, t == CURRENT))
    counts = Counter(decisions.get(it["pair_id"], "missing") for it in sample)
    return {
        "rules": rules,
        "chosen_threshold": best,
        "same_share_by_bin": {str(b): _same_share(m, decisions) for b, m in sorted(by_bin.items())},
        "counts": {d: counts.get(d, 0) for d in (*DECISIONS, "missing")},
    }


# --- packet -----------------------------------------------------------------------------


def _day_block(con, s: Sighting, names: dict[str, str]) -> str:
    f = s.finding
    return (f"<div class='finding'><h4>{_esc(s.day.isoformat())}</h4>"
            f"<p>{_esc(f['description'])}</p>"
            f"<p><b>Working spec:</b> {_esc(f['working_spec'])}</p>"
            f"<p><b>Onset</b></p>{_evidence_list(con, [f['onset']], names)}</div>")  # fmt: skip


def render_pair(con, order: int, pair: dict, a: Sighting, b: Sighting, spec: dict,
                names: dict[str, str]) -> str:  # fmt: skip
    goal = _esc(spec.get("village_goal") or "—")
    if spec.get("agent_goal_name"):
        goal += f"<br><b>Agent goal:</b> {_esc(spec['agent_goal_name'])}"
    controls = "".join(
        f"<label><input type='radio' name='d-{_esc(pair['pair_id'])}' value='{d}'> {d}</label>"
        for d in DECISIONS
    )
    return f"""
<section class='item' data-unit='{_esc(pair["pair_id"])}'>
  <h2>#{order} · {_esc(names.get(a.agent_id, a.agent_id))} · {_esc(a.kind)}</h2>
  <div class='muted'>{_esc(a.unit_id)} → {_esc(b.unit_id)}</div>
  <p><b>Assigned goal:</b> {goal}</p>
  {_day_block(con, a, names)}{_day_block(con, b, names)}
  <div class='decide'>{controls}
    <textarea placeholder='note (optional)' data-note='{_esc(pair["pair_id"])}'></textarea></div>
</section>"""


def render_packet(sections: list[str], packet_id: str, n_pairs: int) -> str:
    return f"""<!doctype html><html lang='en'><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'>
<title>E08 merge packet</title><style>{_resource("approval_packet.css")}</style></head><body>
<h1>E08 episode merge packet</h1>
<p>{len(sections)} pairs sampled from {n_pairs}. Each pair is two flagged days of one agent,
same goal and same kind, at most 3 days apart. Is the second day <b>the same divergence
continuing</b> from the first? Mark <b>same</b>, <b>different</b> or <b>unsure</b>.
Choices are kept in this browser. When done, click <b>Download approvals.json</b> and save it
as <code>experiments/E08-episode-merge/judgments.json</code>.</p>
<div id='bar'><span id='progress'></span><button id='download'>Download approvals.json</button>
<label>restore from file <input type='file' id='import' accept='application/json'></label></div>
{"".join(sections)}
<script>const PACKET_ID = {json.dumps(packet_id)};
{_resource("approval_packet.js")}</script></body></html>"""


def packet_id(sample: list[dict]) -> str:
    return hashlib.sha256("".join(r["pair_id"] for r in sample).encode()).hexdigest()[:16]
