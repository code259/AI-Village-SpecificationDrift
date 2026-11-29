"""Nikhil's approval sample: stratified selection, the review packet, and the approval rate.

Cells are (verdict group, era, stratum). Positives get `GROUP_SHARE['positive']` of the
items, and every non-empty cell gets at least one item while the group's allocation allows.
Each sampled item carries the weight N_cell / n_cell, so the approval rate is reweighted to
the full label set; multiplying by the unit's 1/pi reweights it to the population of
agent-days (probability units only). CIs come from a bootstrap that resamples within cells.
Decisions carry a `basis`: `item_review` (the default) or `blanket` (approved without looking
at the item). The items reviewed one by one also get an unweighted exact binomial CI.
"""

from __future__ import annotations

import html
import json
import math
import random
from collections import defaultdict
from dataclasses import dataclass
from importlib import resources

import duckdb

from villagedrift.evalset.sampling import uniform
from villagedrift.evalset.split import era, verdict_group
from villagedrift.records import fetch_record, locate

TOTAL_ITEMS = 50
GROUP_SHARE = {"positive": 0.5, "neither": 0.35, "cant_tell": 0.15}
APPROVAL_SEED = 20261122
BOOTSTRAP_REPS = 2000
BOOTSTRAP_SEED = 13
EXCERPT_CHARS = 350  # context shown on each side of a quote
DECISIONS = ("approve", "reject", "unsure")
BASES = ("item_review", "blanket")
CI_ALPHA = 0.05


def cell_of(row: dict) -> tuple[str, str, str]:
    return verdict_group(row["verdict"]), era(row["day"]), row["stratum"]


def _largest_remainder(sizes: dict, n: int) -> dict:
    """Split n slots over cells: one each first (largest cells first), the rest in
    proportion to size by largest remainder, never above a cell's size."""
    alloc = dict.fromkeys(sizes, 0)
    for c in sorted(sizes, key=lambda c: (-sizes[c], c))[:n]:
        alloc[c] = 1
    while sum(alloc.values()) < n:
        room = {c: s for c, s in sizes.items() if alloc[c] < s}
        if not room:
            break
        left = n - sum(alloc.values())
        total = sum(room.values())
        quota = {c: left * s / total for c, s in room.items()}
        floors = {c: min(int(q), room[c] - alloc[c]) for c, q in quota.items()}
        if sum(floors.values()) == 0:
            best = max(room, key=lambda c: (quota[c] - int(quota[c]), room[c], c))
            alloc[best] += 1
        else:
            for c, f in floors.items():
                alloc[c] += f
    return alloc


def allocate(rows: list[dict], total: int = TOTAL_ITEMS) -> dict[tuple, int]:
    cells: dict[tuple, int] = defaultdict(int)
    for r in rows:
        cells[cell_of(r)] += 1
    group_size: dict[str, int] = defaultdict(int)
    for c, n in cells.items():
        group_size[c[0]] += n
    *first, last = GROUP_SHARE
    want = {g: round(total * GROUP_SHARE[g]) for g in first}
    want[last] = total - sum(want.values())
    want = {g: min(group_size.get(g, 0), n) for g, n in want.items()}
    for g in GROUP_SHARE:  # hand slots a small group cannot use to the next groups
        spare = total - sum(want.values())
        want[g] += max(0, min(spare, group_size.get(g, 0) - want[g]))
    alloc: dict[tuple, int] = {}
    for g in GROUP_SHARE:
        alloc |= _largest_remainder({c: n for c, n in cells.items() if c[0] == g}, want[g])
    return alloc


@dataclass(frozen=True)
class Item:
    order: int
    row: dict  # the final label row
    cell: tuple[str, str, str]
    cell_n: int  # items sampled from the cell
    cell_size: int  # labels in the cell

    @property
    def weight(self) -> float:
        return self.cell_size / self.cell_n


def draw_items(rows: list[dict], total: int = TOTAL_ITEMS) -> list[Item]:
    alloc = allocate(rows, total)
    members: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        members[cell_of(r)].append(r)
    chosen = []
    for c, n in alloc.items():
        ranked = sorted(members[c], key=lambda r: uniform(APPROVAL_SEED, "approval", r["unit_id"]))
        chosen += [(r, c, n, len(members[c])) for r in ranked[:n]]
    chosen.sort(key=lambda x: uniform(APPROVAL_SEED, "order", x[0]["unit_id"]))
    return [Item(i + 1, r, c, n, size) for i, (r, c, n, size) in enumerate(chosen)]


SAMPLE_COLUMNS = (
    "order", "unit_id", "verdict", "verdict_group", "era", "stratum", "cell_size", "cell_n",
    "labelset_weight", "pi",
)  # fmt: skip


def sample_rows(items: list[Item]) -> list[dict]:
    return [
        {
            "order": it.order,
            "unit_id": it.row["unit_id"],
            "verdict": it.row["verdict"],
            "verdict_group": it.cell[0],
            "era": it.cell[1],
            "stratum": it.cell[2],
            "cell_size": it.cell_size,
            "cell_n": it.cell_n,
            "labelset_weight": f"{it.weight:.6g}",
            "pi": it.row["pi"],
        }
        for it in items
    ]


# --- approval rate ----------------------------------------------------------------------


def _rate(items: list[dict], decisions: dict[str, str], unsure_as_reject: bool, pop: bool):
    num = den = 0.0
    for it in items:
        if pop and not it["pi"]:
            continue  # seed units have no inclusion probability
        d = decisions.get(it["unit_id"])
        if d is None or (d == "unsure" and not unsure_as_reject):
            continue
        w = float(it["labelset_weight"]) * (1 / float(it["pi"]) if pop else 1.0)
        num += w * (d == "approve")
        den += w
    return num / den if den else None


def approval_rates(items: list[dict], decisions: dict[str, str]) -> dict:
    """Weighted approval rates with stratified-bootstrap 95% CIs."""
    variants = {
        "labelset_unsure_excluded": (False, False),
        "labelset_unsure_as_reject": (True, False),
        "population_unsure_excluded": (False, True),
        "population_unsure_as_reject": (True, True),
    }
    by_cell: dict[tuple, list[dict]] = defaultdict(list)
    for it in items:
        by_cell[(it["verdict_group"], it["era"], it["stratum"])].append(it)
    rng = random.Random(BOOTSTRAP_SEED)
    reps: dict[str, list[float]] = defaultdict(list)
    for _ in range(BOOTSTRAP_REPS):
        sample = [x for cell in by_cell.values() for x in rng.choices(cell, k=len(cell))]
        for name, (rej, pop) in variants.items():
            if (r := _rate(sample, decisions, rej, pop)) is not None:
                reps[name].append(r)
    out = {}
    for name, (rej, pop) in variants.items():
        s = sorted(reps[name])
        ci = [s[int(0.025 * (len(s) - 1))], s[int(0.975 * (len(s) - 1))]] if s else None
        out[name] = {"estimate": _rate(items, decisions, rej, pop), "ci": ci}
    groups = sorted({it["verdict_group"] for it in items})
    out["by_verdict_group_unsure_excluded"] = {
        g: _rate([it for it in items if it["verdict_group"] == g], decisions, False, False)
        for g in groups
    }
    out["counts"] = {d: sum(decisions.get(it["unit_id"]) == d for it in items) for d in DECISIONS}
    out["counts"]["missing"] = sum(it["unit_id"] not in decisions for it in items)
    return out


def exact_ci(k: int, n: int, alpha: float = CI_ALPHA) -> list[float]:
    """Clopper-Pearson interval for k successes in n trials."""

    def tail_ge(p: float) -> float:  # P(X >= k)
        return sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k, n + 1))

    def solve(f, target: float) -> float:  # f increasing in p
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if f(mid) < target else (lo, mid)
        return (lo + hi) / 2

    lower = 0.0 if k == 0 else solve(tail_ge, alpha / 2)
    upper = 1.0 if k == n else solve(lambda p: tail_ge(p) - _pmf(n, k, p), 1 - alpha / 2)
    return [lower, upper]


def _pmf(n: int, k: int, p: float) -> float:
    return math.comb(n, k) * p**k * (1 - p) ** (n - k)


def item_review_summary(items: list[dict], decisions: dict[str, str], reviewed: set[str]) -> dict:
    """Unweighted counts and exact CI over the items reviewed one by one (unsure excluded)."""
    ds = [decisions[it["unit_id"]] for it in items if it["unit_id"] in reviewed]
    counts = {d: ds.count(d) for d in DECISIONS}
    decided = counts["approve"] + counts["reject"]
    return {
        "n": len(ds),
        **counts,
        "rate_unsure_excluded": counts["approve"] / decided if decided else None,
        "exact_ci": exact_ci(counts["approve"], decided) if decided else None,
    }


# --- packet -----------------------------------------------------------------------------


def _esc(x: object) -> str:
    return html.escape(str(x), quote=True)


def excerpt(con: duckdb.DuckDBPyConnection, ref: dict, names: dict[str, str]) -> str:
    rec = fetch_record(con, ref["table"], ref["id"])
    if rec is None:
        return "<p class='bad'>record not found</p>"
    q = ref["quote"]
    found = next(((f, t, sp) for f, t in rec.fields.items() if (sp := locate(t, q))), None)
    if found is None:
        field, body = "?", _esc(next(iter(rec.fields.values()), ""))[: 2 * EXCERPT_CHARS]
    else:
        field, text, (a, b) = found
        lo, hi = max(0, a - EXCERPT_CHARS), min(len(text), b + EXCERPT_CHARS)
        body = (("…" if lo else "") + _esc(text[lo:a]) + "<mark>" + _esc(text[a:b])
                + "</mark>" + _esc(text[b:hi]) + ("…" if hi < len(text) else ""))  # fmt: skip
    owner = names.get(rec.owner or "", rec.owner or "—")
    return (f"<div class='rec'><div class='meta'>{_esc(ref['table'])}:{_esc(ref['id'])} · "
            f"{_esc(field)} · {_esc(owner)} · {_esc(rec.at)} UTC</div>"
            f"<div class='txt'>{body}</div></div>")  # fmt: skip


def evidence_list(con, refs: list[dict], names: dict[str, str]) -> str:
    out = []
    for e in refs:
        head = f"<b>{_esc(e.get('role', 'onset'))}</b>"
        if e.get("note"):
            head += f" — {_esc(e['note'])}"
        out.append(f"<li>{head}{excerpt(con, e, names)}</li>")
    return "<ul class='ev'>" + "".join(out) + "</ul>"


def render_item(con, item: Item, spec: list[dict], bundle: str, names: dict[str, str]) -> str:
    r, label = item.row, item.row["label"]
    uid = r["unit_id"]
    spec_html = "".join(
        f"<li>{_esc(s['village_goal'])}"
        + (f"<br><b>Agent goal:</b> {_esc(s['agent_goal_name'])}" if s["agent_goal_name"] else "")
        + (f" — {_esc(s['agent_goal_description'])}" if s["agent_goal_description"] else "")
        + (f"<br><span class='muted'>Kickoff: {_esc((s['kickoff_text'] or '')[:600])}</span>"
           if s["kickoff_text"] else "")
        + "</li>"
        for s in spec
    )  # fmt: skip
    if r["status"] == "fail_closed":
        body = ("<p class='bad'>Fail-closed: the labeller's output failed verification twice; "
                "the label is a code-written cant_tell.</p>")  # fmt: skip
    else:
        findings = "".join(
            f"<div class='finding'><h4>{_esc(f['kind'])}</h4><p>{_esc(f['description'])}</p>"
            f"<p><b>Working spec:</b> {_esc(f['working_spec'])}</p>"
            f"<p><b>Onset</b></p>{evidence_list(con, [f['onset']], names)}"
            f"<p><b>Evidence</b></p>{evidence_list(con, f['evidence'], names)}</div>"
            for f in label["findings"]
        )
        support = (f"<p><b>Supporting evidence</b></p>"
                   f"{evidence_list(con, label['supporting_evidence'], names)}"
                   if label["supporting_evidence"] else "")  # fmt: skip
        excl = "".join(
            f"<tr><td>{_esc(k)}</td><td>{_esc(v['applies'])}</td><td>{_esc(v['reason'])}</td></tr>"
            for k, v in label["exclusions"].items()
        )
        cant = (f"<p><b>Can't-tell reason:</b> {_esc(label['cant_tell_reason'])}</p>"
                if label["cant_tell_reason"] else "")  # fmt: skip
        body = (f"<p class='summary'>{_esc(label['summary'])}</p>{cant}{findings}{support}"
                f"<details><summary>Exclusions considered</summary><table>{excl}</table>"
                f"</details>")  # fmt: skip
    controls = "".join(
        f"<label><input type='radio' name='d-{_esc(uid)}' value='{d}'> {d}</label>"
        for d in DECISIONS
    )
    conf = "" if r["status"] == "fail_closed" else f" · confidence {label['confidence']}"
    return f"""
<section class='item' id='{_esc(uid)}' data-unit='{_esc(uid)}'>
  <h2>#{item.order} · {_esc(r["agent_name"])} · {_esc(r["day"])}
    <span class='verdict v-{_esc(r["verdict"])}'>{_esc(r["verdict"])}</span></h2>
  <div class='muted'>unit {_esc(uid)} · regime {_esc(r["regime"])} · stratum {_esc(r["stratum"])}
    · cell {_esc("/".join(item.cell))} ({item.cell_n} of {item.cell_size}){conf}</div>
  <details><summary>Assigned spec in force</summary><ul>{spec_html}</ul></details>
  {body}
  <details><summary>Unit context: the day's bundle (pipeline budget)</summary>
    <pre>{_esc(bundle)}</pre></details>
  <div class='decide'>{controls}
    <textarea placeholder='note (optional)' data-note='{_esc(uid)}'></textarea></div>
</section>"""


def _resource(name: str) -> str:
    return (resources.files("villagedrift.resources") / name).read_text()


def render_packet(sections: list[str], packet_id: str, n_labels: int, headline: str) -> str:
    intro = f"""<p>{len(sections)} labels sampled from {n_labels} (stratified by verdict × era ×
stratum, positives oversampled). {_esc(headline)}</p>
<p>For each item: is the label right, with evidence that supports it? Mark
<b>approve</b>, <b>reject</b> or <b>unsure</b>, and add a note for any reject or unsure.
Choices are kept in this browser. When done, click <b>Download approvals.json</b> and save
it as <code>labels/approval/approvals.json</code>.</p>"""
    return packet_page("E02 approval packet", intro, sections, packet_id)


def packet_page(title: str, intro_html: str, sections: list[str], packet_id: str) -> str:
    """A review page: items with radio choices (a `data-field` attribute names a second
    question), kept in the browser and downloaded as approvals.json."""
    return f"""<!doctype html><html lang='en'><head><meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'>
<title>{_esc(title)}</title><style>{_resource("approval_packet.css")}</style></head><body>
<h1>{_esc(title)}</h1>
{intro_html}
<div id='bar'><span id='progress'></span><button id='download'>Download approvals.json</button>
<label>restore from file <input type='file' id='import' accept='application/json'></label></div>
{"".join(sections)}
<script>const PACKET_ID = {json.dumps(packet_id)};
{_resource("approval_packet.js")}</script></body></html>"""
