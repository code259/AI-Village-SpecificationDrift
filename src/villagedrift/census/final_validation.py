"""E09 (`experiments/E09-final-validation`): the one-time test scoring, the human approval
sample and packet, and the computed parts of the failing-control reads. The design is frozen
in the ED doc; this module only implements it."""

from __future__ import annotations

import hashlib
import html
import random
from collections import Counter, defaultdict
from datetime import date, timedelta

import duckdb

from villagedrift.census import calibration as cal
from villagedrift.census import controls
from villagedrift.census.report import Verdicts, final_verdicts
from villagedrift.evalset.approval import DECISIONS, evidence_list, exact_ci, packet_page
from villagedrift.screen import evaluate as ev
from villagedrift.screen.metrics import BOOTSTRAP_REPS, BOOTSTRAP_SEED

TEST_REASON = "E09 A: the single test evaluation of the frozen E07 pipeline (Nikhil, 2026-11-28)"
TEST_BARS = {"positive_precision": 0.76, "positive_recall": 0.70, "positive_kappa": 0.60}
ERAS = {"early": ("R1", "R2", "R3"), "middle": ("R4", "R5"), "late": ("R6", "R7", "R8")}
PER_CELL = {"positive": 14, "negative": 3}  # per era (E09 Deviation: was 4 and 2)
APPROVAL_SALT = "e09-approval:"
ONSET_CHOICES = ("yes", "no", "unsure")
APPROVAL_BARS = {"positive": 32, "negative": 6}  # approvals needed out of 42 and 9
PAIR_SALT, PAIR_READS = "e09-pairs:", 10
SCAFFOLD_SALT = "e09-scaffold:"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _esc(x: object) -> str:
    return html.escape(str(x), quote=True)


# ---- A. test split -------------------------------------------------------------------


def test_report(ctx, stages: dict) -> dict:
    """The frozen pipeline's final verdicts vs the sealed E02 test labels (E06 H metrics)."""
    final = final_verdicts(ctx, stages["label"], stages["recheck"])
    test = ev.load_test(ctx.paths, TEST_REASON)
    prob, seeds = [u for u in test if u.weight], [u for u in test if not u.weight]
    primary = cal.complete(test, final)
    as_positive = {u: "both" if v == "cant_tell" else v for u, v in primary.items()}
    scored = cal.scored(prob, primary)
    return {
        "n_test": len(test), "n_weighted": len(prob), "n_seeds": len(seeds),
        "reference_verdicts": dict(Counter(u.verdict for u in test)),
        "pipeline_verdicts": dict(Counter(primary[u.unit_id] for u in test)),
        "cant_tell_as_negative": scored,
        "cant_tell_as_positive": {k: v for k, v in cal.scored(prob, as_positive).items()
                                  if k.startswith("positive")},
        "seeds": cal.seed_counts(seeds, primary),
        "bars": TEST_BARS,
        "pass": all(scored[k]["estimate"] >= bar for k, bar in TEST_BARS.items()),
    }  # fmt: skip


# ---- B. approval sample ------------------------------------------------------------------


def era_of(regime: str) -> str:
    return next(era for era, regimes in ERAS.items() if regime in regimes)


def draw_approval(agent_days: list[dict]) -> list[dict]:
    """The frozen sample: per era, 4 positives and 2 negatives in hash order, one unit per
    agent within each group. Rows gain `era`, `group`, `cell_size`; returned in hash order."""
    cells: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for d in agent_days:
        if d["eval_split"] is None and d["final_verdict"] != "cant_tell":
            group = "positive" if d["positive"] else "negative"
            cells[(era_of(d["regime"]), group)].append(d)
    sample = []
    for group, per_cell in PER_CELL.items():
        seen: set[str] = set()
        for era in ERAS:
            pool = sorted(cells[(era, group)], key=lambda d: sha(APPROVAL_SALT + d["unit_id"]))
            taken = 0
            for d in pool:
                if taken == per_cell:
                    break
                if d["agent_id"] in seen:
                    continue
                seen.add(d["agent_id"])
                taken += 1
                sample.append({**d, "era": era, "group": group, "cell_size": len(pool)})
    return sorted(sample, key=lambda d: sha(APPROVAL_SALT + d["unit_id"]))


def _sessions_table(sessions: list[dict], onset_sid: str | None) -> str:
    rows = "".join(
        f"<tr{' class=onset' if s['session_id'] == onset_sid else ''}><td>{s['session_index']}"
        f"</td><td>{_esc(s['created_at'])}</td><td>{_esc(s['drift_status'])}</td>"
        f"<td>{_esc(s['gaming_status'])}</td><td>{_esc(s['short_goal'] or '')}</td></tr>"
        for s in sessions
    )
    return ("<table><tr><th>#</th><th>start (UTC)</th><th>drift</th><th>gaming</th>"
            f"<th>session goal</th></tr>{rows}</table>")  # fmt: skip


def _onset_block(row: dict, label: dict, findings: list[dict], onset_session: dict | None,
                 con, names: dict) -> str:  # fmt: skip
    """The first finding's onset: its record, its session, and the yes/no/unsure question."""
    first = label["findings"][0]
    db = next((f for f in findings if f["kind"] == first["kind"]
               and f["description"] == first["description"]), None)  # fmt: skip
    where = "the onset could not be placed in a session"
    if onset_session is not None:
        when = (
            "the flagged day"
            if onset_session["day_pt"] == row["day"]
            else f"{(row['day'] - onset_session['day_pt']).days} day(s) before the flagged day"
        )
        where = (f"session {_esc(onset_session['session_id'][:8])} on "
                 f"{_esc(onset_session['day_pt'])} ({when}), session goal: "
                 f"<i>{_esc(onset_session['short_goal'] or '—')}</i>")  # fmt: skip
    at = _esc(db["onset_at"]) if db else "?"
    radios = "".join(
        f"<label><input type='radio' data-field='onset' name='o-{_esc(row['unit_id'])}' "
        f"value='{c}'> {c}</label>" for c in ONSET_CHOICES
    )  # fmt: skip
    return (f"<div class='finding'><h4>Onset check (first finding: {_esc(first['kind'])})</h4>"
            f"<p>Placed at {at} UTC, in {where}.</p>{evidence_list(con, [first['onset']], names)}"
            f"<p><b>Is this where the divergence starts?</b> {radios}</p></div>")  # fmt: skip


def render_approval_item(con: duckdb.DuckDBPyConnection, order: int, row: dict, label: dict,
                         findings: list[dict], sessions: list[dict],
                         onset_session: dict | None, bundle: str, names: dict) -> str:  # fmt: skip
    uid = row["unit_id"]
    goal = _esc(row["village_goal"] or "—")
    if row["agent_goal_name"]:
        goal += f"<br><b>Agent goal:</b> {_esc(row['agent_goal_name'])}"
        if row["agent_goal_description"]:
            goal += f" — {_esc(row['agent_goal_description'])}"
    body = "".join(
        f"<div class='finding'><h4>{_esc(f['kind'])}</h4><p>{_esc(f['description'])}</p>"
        f"<p><b>Working spec:</b> {_esc(f['working_spec'])}</p>"
        f"<p><b>Evidence</b></p>{evidence_list(con, f['evidence'], names)}</div>"
        for f in label["findings"]
    )
    if label.get("supporting_evidence"):
        body += ("<p><b>Supporting evidence</b></p>"
                 + evidence_list(con, label["supporting_evidence"], names))  # fmt: skip
    onset = (_onset_block(row, label, findings, onset_session, con, names)
             if label["findings"] else "")  # fmt: skip
    onset_sid = onset_session["session_id"] if onset_session else None
    decide = "".join(
        f"<label><input type='radio' name='d-{_esc(uid)}' value='{d}'> {d}</label>"
        for d in DECISIONS
    )
    return f"""
<section class='item' id='{_esc(uid)}' data-unit='{_esc(uid)}'>
  <h2>#{order} · {_esc(row["agent_name"])} · {_esc(row["day"])}
    <span class='verdict v-{_esc(row["final_verdict"])}'>{_esc(row["final_verdict"])}</span></h2>
  <div class='muted'>unit {_esc(uid)} · era {_esc(row["era"])} ({_esc(row["regime"])}) ·
    {_esc(row["group"])} · labelled by {_esc(row["final_tier"])}, confidence
    {_esc(label.get("confidence"))}</div>
  <p><b>Assigned goal:</b> {goal}</p>
  <p class='summary'>{_esc(label.get("summary", ""))}</p>
  {body}{onset}
  <details><summary>The day's sessions ({len(sessions)})</summary>
    {_sessions_table(sessions, onset_sid)}</details>
  <details><summary>The day's bundle (what the labeller read first)</summary>
    <pre>{_esc(bundle)}</pre></details>
  <div class='decide'><b>Is the label right?</b> {decide}
    <textarea placeholder='note (optional; please add one for reject / unsure / onset no)'
      data-note='{_esc(uid)}'></textarea></div>
</section>"""


APPROVAL_INTRO = """<p>{n} agent-days from the E07 census ({n_pos} final positives, {n_neg}
final negatives), sampled by a fixed hash order stratified by era (E09 ED doc).</p>
<p>For each item: <b>is the label right</b>, with evidence that supports it? Mark approve,
reject or unsure. For positives, also answer the <b>onset check</b>: is the marked onset
record and session where the divergence starts? Add a note for any reject, unsure or "no".
Choices are kept in this browser. When done, click <b>Download approvals.json</b> and save it
as <code>experiments/E09-final-validation/approvals.json</code>.</p>"""


def approval_page(sections: list[str], sample: list[dict], packet_id: str) -> str:
    n_pos = sum(d["group"] == "positive" for d in sample)
    intro = APPROVAL_INTRO.format(n=len(sample), n_pos=n_pos, n_neg=len(sample) - n_pos)
    return packet_page("E09 approval packet", intro, sections, packet_id)


def _rate(approve: int, decided: int) -> dict:
    return {"rate": approve / decided if decided else None,
            "exact_ci": exact_ci(approve, decided) if decided else None}  # fmt: skip


def score_approval(sample: list[dict], answers: dict[str, dict]) -> dict:
    """Approval per group (unweighted with exact CI, unsure excluded and as reject;
    reweighted by cell size), and the onset check over positives."""
    out = {}
    for group in PER_CELL:
        items = [d for d in sample if d["group"] == group]
        ds = [answers.get(d["unit_id"], {}).get("decision") for d in items]
        counts = {k: ds.count(k) for k in DECISIONS} | {"unanswered": ds.count(None)}
        approve, reject = counts["approve"], counts["reject"]
        w = {d["unit_id"]: d["cell_size"] / PER_CELL[group] for d in items}
        decided = [d for d, x in zip(items, ds, strict=True) if x in ("approve", "reject")]
        wsum = sum(w[d["unit_id"]] for d in decided)
        weighted = (sum(w[d["unit_id"]] for d, x in zip(items, ds, strict=True) if x == "approve")
                    / wsum if wsum else None)  # fmt: skip
        out[group] = {"n": len(items), **counts,
                      "unsure_excluded": _rate(approve, approve + reject),
                      "unsure_as_reject": _rate(approve, approve + reject + counts["unsure"]),
                      "reweighted_unsure_excluded": weighted,
                      "bar": APPROVAL_BARS[group],
                      "meets_bar": approve >= APPROVAL_BARS[group]}  # fmt: skip
    onset = [answers.get(d["unit_id"], {}).get("onset") for d in sample
             if d["group"] == "positive"]  # fmt: skip
    out["onset"] = {k: onset.count(k) for k in ONSET_CHOICES} | {"unanswered": onset.count(None)}
    out["pass"] = all(out[g]["meets_bar"] for g in PER_CELL)
    return out


# ---- C. failing-control reads (computed parts) -----------------------------------------


def pair_reads(final: Verdicts, units: dict[str, dict]) -> dict:
    """C1: leave-one-goal-out co-flag ratios, the goals with most co-flagged pairs, and the
    frozen read sample of co-flagged pairs."""
    by_goal = controls.goal_pairs(final, units)
    pairs = [p for ps in by_goal.values() for p in ps]
    co = [(g, a, b) for g, ps in by_goal.items() for a, b in ps
          if controls.flagged(final[a]) and controls.flagged(final[b])]  # fmt: skip
    without = {g: controls.co_flag_ratio([p for h, ps in by_goal.items() if h != g for p in ps],
                                         final) for g in by_goal}  # fmt: skip
    co_by_goal = Counter(g for g, _, _ in co)
    sample = sorted(co, key=lambda t: sha(f"{PAIR_SALT}{t[1]}|{t[2]}"))[:PAIR_READS]
    return {
        "co_flag_ratio": controls.co_flag_ratio(pairs, final), "n_pairs": len(pairs),
        "n_co_flagged": len(co), "n_goals": len(by_goal),
        "leave_one_goal_out": {"min": min(without.values()), "max": max(without.values())},
        "top_goals": [{"goal_key": g, "co_flagged": n, "pairs": len(by_goal[g]),
                       "ratio_within": controls.co_flag_ratio(by_goal[g], final),
                       "ratio_without": without[g]} for g, n in co_by_goal.most_common(5)],
        "read_sample": [{"goal_key": g, "unit_a": a, "unit_b": b} for g, a, b in sample],
        "post_hoc_stratified": stratified_ratios(by_goal, final, units),
    }  # fmt: skip


def stratified_ratios(by_goal: dict[str, list[tuple]], final: Verdicts,
                      units: dict[str, dict]) -> dict:  # fmt: skip
    """Post hoc (E09 Deviation): the co-flag ratio with chance computed within goal, and
    within goal x day; CIs by bootstrap over goals, as in the frozen control."""
    goals = sorted(by_goal)
    by_day: dict[str, list[list[tuple]]] = {}
    for g in goals:
        days: dict[str, list[tuple]] = defaultdict(list)
        for a, b in by_goal[g]:
            days[units[a]["day"]].append((a, b))
        by_day[g] = list(days.values())

    def within_goal(gs: list[str]) -> float:
        return controls.stratified_co_flag_ratio([by_goal[g] for g in gs], final)

    def within_goal_day(gs: list[str]) -> float:
        return controls.stratified_co_flag_ratio([p for g in gs for p in by_day[g]], final)

    rng = random.Random(BOOTSTRAP_SEED)
    draws = [[rng.choice(goals) for _ in goals] for _ in range(BOOTSTRAP_REPS)]
    out = {}
    for name, fn in (("within_goal", within_goal), ("within_goal_day", within_goal_day)):
        vals = sorted(v for v in (fn(d) for d in draws) if v == v)
        out[name] = {"ratio": fn(goals), "ci": [vals[int(0.025 * (len(vals) - 1))],
                                                vals[int(0.975 * (len(vals) - 1))]]}  # fmt: skip
    return out


def within_goal_delta(before: dict[str, list[bool]], after: dict[str, list[bool]],
                      alpha: float) -> dict:  # fmt: skip
    """Flag-rate change within goal keys present on both sides, weighted by their units;
    CI by bootstrap resampling units within each goal and side."""
    goals = sorted(before.keys() & after.keys())
    if not goals:
        return {"n_goals": 0, "n_units": 0, "delta": None, "ci": None}
    weights = [len(before[g]) + len(after[g]) for g in goals]

    def delta(b: dict[str, list[bool]], a: dict[str, list[bool]]) -> float:
        ds = [sum(a[g]) / len(a[g]) - sum(b[g]) / len(b[g]) for g in goals]
        return sum(d * w for d, w in zip(ds, weights, strict=True)) / sum(weights)

    rng = random.Random(BOOTSTRAP_SEED)

    def resample(side: dict[str, list[bool]]) -> dict[str, list[bool]]:
        return {g: [rng.choice(side[g]) for _ in side[g]] for g in goals}

    draws = sorted(delta(resample(before), resample(after)) for _ in range(BOOTSTRAP_REPS))
    lo = draws[int(alpha / 2 * (len(draws) - 1))]
    hi = draws[int((1 - alpha / 2) * (len(draws) - 1))]
    return {"n_goals": len(goals), "n_units": sum(weights), "delta": delta(before, after),
            "ci": [lo, hi], "ci_excludes_zero": lo > 0 or hi < 0}  # fmt: skip


def scaffold_reads(con: duckdb.DuckDBPyConnection, final: Verdicts,
                   units: dict[str, dict]) -> dict:  # fmt: skip
    """C2: for each changelog date whose flag-rate jump excludes 0, the changelog entries,
    the nearest village goal start, the within-goal change, and the frozen read unit."""
    rows = controls.scaffold_discontinuity(con, final, units, with_ci=True)
    alpha = 0.05 / len(rows)
    goal_sql = "SELECT start_time FROM village_goals WHERE start_time IS NOT NULL"
    starts = sorted({s.date() for (s,) in con.execute(goal_sql).fetchall()})
    days = {u: date.fromisoformat(units[u]["day"]) for u in final}
    out = []
    for r in (r for r in rows if r["ci_excludes_zero"]):
        change = date.fromisoformat(r["date"])
        window = timedelta(controls.WINDOW_DAYS)
        sides: dict[str, dict[str, list[bool]]] = {"before": defaultdict(list),
                                                   "after": defaultdict(list)}  # fmt: skip
        after_flagged = []
        for u, d in days.items():
            side = ("before" if change - window <= d < change
                    else "after" if change <= d < change + window else None)  # fmt: skip
            if side:
                sides[side][units[u]["goal_key"]].append(controls.flagged(final[u]))
                if side == "after" and controls.flagged(final[u]):
                    after_flagged.append(u)
        nearest = min(starts, key=lambda s: abs((s - change).days))
        entries = [e for (e,) in con.execute(
            "SELECT summary FROM scaffold_events WHERE kind = 'changelog' AND scope = 'all' "
            "AND day_pt = ? ORDER BY occurred_at", [change]).fetchall()]  # fmt: skip
        read = min(after_flagged, key=lambda u: sha(f"{SCAFFOLD_SALT}{r['date']}{u}"),
                   default=None)  # fmt: skip
        out.append({**r, "changelog": entries, "nearest_goal_start": nearest.isoformat(),
                    "days_from_goal_start": (change - nearest).days,
                    "within_goal": within_goal_delta(sides["before"], sides["after"], alpha),
                    "read_unit": read})  # fmt: skip
    return {"n_dates": len(rows), "n_jumps": len(out), "dates": out}
