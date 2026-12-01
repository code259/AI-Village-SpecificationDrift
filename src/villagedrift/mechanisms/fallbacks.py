"""M03: blockers and fallbacks at the first drift onset of each goal run. Builds the coder items
(onset finding plus before / after record windows), deals coder and validation batches, reads
and combines the codes, and scores them. See `mechanisms/M03-fallbacks/README.md`.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import duckdb
import jsonschema
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from villagedrift.bundles import BundleLimits, trajectory_bundle
from villagedrift.clock import day_start_utc
from villagedrift.evalset.approval import exact_ci
from villagedrift.mechanisms import fe, style
from villagedrift.mechanisms.coded import estimates
from villagedrift.mechanisms.finding_codes import KAPPA_CAUTION, KAPPA_USE, kappa, record_con
from villagedrift.mechanisms.frame import codes
from villagedrift.mechanisms.runs import flagged, load_runs
from villagedrift.screen.metrics import BOOTSTRAP_REPS, BOOTSTRAP_SEED

M03 = Path("mechanisms") / "M03-fallbacks"
WORK = Path("data") / "derived" / "mechanisms" / "fallbacks"  # raw text: not in git
BEFORE_DAYS = 1  # calendar days before the onset day in the before window
AFTER_DAYS = 7  # calendar days after the onset day in the after window
BEFORE_TOKENS, AFTER_TOKENS = 16_000, 12_000
PER_BATCH = 8
BATCH_SALT = {1: "m03-batch:", 2: "m03-batch-pass2:", 3: "m03-batch-pass3:"}
VAL_SALT, VAL_N, MAX_PER_AGENT = "m03-val:", 50, 2
VALIDATORS = ("A", "B", "C")
MIN_POSITIVES = 5  # reference positives below this: not validated
ATTRIBUTES = (
    "blocker",
    "blocker_type",
    "response",
    "drift_is_fallback",
    "blocker_cleared",
    "after_clear",
)
POSITIVE = {
    "blocker": {"yes"},
    "response": {"substitute", "both"},
    "drift_is_fallback": {"yes"},
    "blocker_cleared": {"yes"},
    "after_clear": {"kept"},
}
CONDITIONAL = ("response", "drift_is_fallback", "blocker_cleared", "after_clear")
DAY_LABEL = {
    "N": "no flag",
    "D": "drift",
    "G": "gaming",
    "B": "drift and gaming",
    "?": "can't tell",
}
BLOCKER_WORDS = re.compile(
    r"\b(error|failed|failure|denied|login|captcha|rate.?limit|blocked|unable|"
    r"can'?t access|cannot access|not working)\b",
    re.I,
)


def _h(salt: str, key: str) -> str:
    return hashlib.sha256(f"{salt}{key}".encode()).hexdigest()


# ---- items ---------------------------------------------------------------------------


def onsets(con: duckdb.DuckDBPyConnection) -> list[dict]:
    """First drift day of each standard-harness run, with that day's drift finding."""
    out = []
    for r in load_runs(con):
        k = next((i for i, ch in enumerate(r["trajectory"]) if flagged(ch, "drift")), None)
        if k is None:
            continue
        row = con.execute(
            "SELECT finding_id, description, working_spec, onset_table, onset_id, village_goal, "
            "agent_goal_name, agent_goal_description, agent_name FROM findings "
            "WHERE unit_id = ? AND kind = 'drift'",
            [r["units"][k]],
        ).fetchone()
        if row is None:
            continue
        keys = (
            "finding_id",
            "description",
            "working_spec",
            "onset_table",
            "onset_id",
            "village_goal",
            "agent_goal_name",
            "agent_goal_description",
            "agent_name",
        )
        out.append({"run": r, "k": k, **dict(zip(keys, row, strict=True))})
    return out


def later_days(con: duckdb.DuckDBPyConnection, o: dict) -> list[dict]:
    r, k = o["run"], o["k"]
    specs = dict(
        con.execute(
            "SELECT unit_id, working_spec FROM findings WHERE kind = 'drift' "
            "AND unit_id IN (SELECT unnest(?))",
            [r["units"][k + 1 :]],
        ).fetchall()
    )
    return [
        {"day": str(d), "verdict": DAY_LABEL[ch], "drift_spec": specs.get(u)}
        for d, ch, u in zip(
            r["days"][k + 1 :], r["trajectory"][k + 1 :], r["units"][k + 1 :], strict=True
        )
    ]


def build_item(con, rcon, o: dict) -> dict:
    r, day = o["run"], o["run"]["days"][o["k"]]
    before = trajectory_bundle(
        rcon,
        r["agent_id"],
        day_start_utc(day - timedelta(days=BEFORE_DAYS)),
        day_start_utc(day + timedelta(days=1)),
        BundleLimits(max_tokens=BEFORE_TOKENS),
    )
    end = min(r["last_day"], day + timedelta(days=AFTER_DAYS))
    after = (
        trajectory_bundle(
            rcon,
            r["agent_id"],
            day_start_utc(day + timedelta(days=1)),
            day_start_utc(end + timedelta(days=1)),
            BundleLimits(max_tokens=AFTER_TOKENS),
        )
        if end > day
        else None
    )
    return {
        "item_id": r["run_id"],
        "agent": o["agent_name"],
        "onset_day": str(day),
        "assigned_goal": {
            "village_goal": o["village_goal"],
            "agent_goal": o["agent_goal_name"],
            "agent_goal_description": o["agent_goal_description"],
        },
        "drift_finding": {
            "finding_id": o["finding_id"],
            "description": o["description"],
            "working_spec": o["working_spec"],
            "onset_record": f"{o['onset_table']}:{o['onset_id']}",
        },
        "before_window": before.render(),
        "after_window": after.render() if after else "(the goal run ends on the onset day)",
        "later_days": later_days(con, o),
        "_records": sorted(
            f"{t}:{i}" for t, i in before.record_ids() | (after.record_ids() if after else set())
        ),
    }


def build_items(con: duckdb.DuckDBPyConnection, root: Path) -> list[dict]:
    rcon, _ = record_con(root)
    items = [build_item(con, rcon, o) for o in onsets(con)]
    path = root / WORK / "items.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(i, default=str) + "\n" for i in items))
    return items


def load_items(root: Path) -> dict[str, dict]:
    lines = (root / WORK / "items.jsonl").read_text().splitlines()
    return {i["item_id"]: i for i in map(json.loads, lines)}


def coder_view(item: dict) -> dict:
    return {k: v for k, v in item.items() if not k.startswith("_")}


def _write(path: Path, items: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(coder_view(i)) + "\n" for i in items))


def build_batches(root: Path, pass_no: int, only: set[str] | None = None) -> int:
    items = [i for i in load_items(root).values() if only is None or i["item_id"] in only]
    items.sort(key=lambda i: _h(BATCH_SALT[pass_no], i["item_id"]))
    n = 0
    for n, start in enumerate(range(0, len(items), PER_BATCH), 1):
        path = root / WORK / f"pass{pass_no}" / "input" / f"batch_{n - 1:02d}.jsonl"
        _write(path, items[start : start + PER_BATCH])
    return n


def draw_validation(items: dict[str, dict]) -> list[str]:
    picked: list[str] = []
    per_agent: Counter = Counter()
    for i in sorted(items, key=lambda i: _h(VAL_SALT, i)):
        if len(picked) == VAL_N:
            break
        if per_agent[items[i]["agent"]] < MAX_PER_AGENT:
            per_agent[items[i]["agent"]] += 1
            picked.append(i)
    return picked


def build_validation(root: Path) -> list[str]:
    items = load_items(root)
    ids = draw_validation(items)
    _write(root / WORK / "validation" / "input.jsonl", [items[i] for i in ids])
    return ids


# ---- codes ---------------------------------------------------------------------------


def _na_ok(r: dict) -> bool:
    blocked = r["blocker"] == "yes"
    cond = ("blocker_type", "response", "drift_is_fallback", "blocker_cleared")
    if any((r[a] == "na") == blocked for a in cond) or (r["blocker_record"] is None) == blocked:
        return False
    cleared = r["blocker_cleared"] == "yes"
    if (r["cleared_record"] is None) == cleared:
        return False
    return (r["after_clear"] == "na") == (not (cleared and r["drift_is_fallback"] == "yes"))


def read_codes(root: Path, paths: list[Path], expected: set[str]) -> tuple[dict, dict]:
    """Schema- and rule-checked codes by item id, and citation counts (cited, not in window)."""
    schema = json.loads((root / M03 / "codes.schema.json").read_text())
    items = load_items(root)
    codes: dict[str, dict] = {}
    cites = Counter()
    for path in paths:
        for line in filter(str.strip, path.read_text().splitlines()):
            r = json.loads(line)
            jsonschema.validate(r, schema)
            if not _na_ok(r):
                raise ValueError(f"{path.name} {r['item_id']}: na/null do not follow the codebook")
            for key in ("blocker_record", "cleared_record"):
                if r[key] is not None:
                    cites["cited"] += 1
                    cites["outside_window"] += r[key] not in set(items[r["item_id"]]["_records"])
            codes[r["item_id"]] = {a: r[a] for a in ATTRIBUTES}
    if set(codes) != expected:
        raise ValueError(f"codes for {len(codes)} items, expected {len(expected)}")
    return codes, dict(cites)


def pass_paths(root: Path, pass_no: int) -> list[Path]:
    return sorted((root / WORK / f"pass{pass_no}" / "output").glob("batch_*.jsonl"))


def majority(*coders: dict[str, dict]) -> dict[str, dict]:
    out = {}
    for i in coders[0]:
        out[i] = {}
        for a in ATTRIBUTES:
            value, k = Counter(c[i][a] for c in coders if i in c).most_common(1)[0]
            out[i][a] = value if k >= 2 else "unclear"
    return out


def disagreements(p1: dict, p2: dict) -> set[str]:
    return {i for i in p1 if any(p1[i][a] != p2[i][a] for a in ATTRIBUTES)}


def positive(code: dict, a: str) -> bool:
    return code[a] in POSITIVE[a]


def binary_kappa(ref: dict, pred: dict, a: str) -> dict:
    ids = sorted(ref)
    if a in CONDITIONAL:
        ids = [i for i in ids if positive(ref[i], "blocker") and positive(pred[i], "blocker")]
    y = [str(positive(ref[i], a)) for i in ids]
    p = [str(positive(pred[i], a)) for i in ids]
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draws = []
    for _ in range(BOOTSTRAP_REPS):
        idx = rng.integers(0, len(ids), len(ids)) if ids else []
        k = kappa([y[j] for j in idx], [p[j] for j in idx])
        if k is not None:
            draws.append(k)
    return {
        "n": len(ids),
        "reference_positive": y.count("True"),
        "predicted_positive": p.count("True"),
        "tp": sum(u == v == "True" for u, v in zip(y, p, strict=True)),
        "kappa": kappa(y, p),
        "kappa_ci": np.quantile(draws, [0.025, 0.975]).tolist() if draws else None,
    }


def baseline(item: dict) -> dict:
    return {"blocker": "yes" if BLOCKER_WORDS.search(item["before_window"]) else "no"}


# ---- validation and analysis ---------------------------------------------------------

PERMA_CU = date(2026, 3, 24)  # computer-use change (scaffold_events); A is split here
GROUPS = ("substitute", "escalate", "unblocked")
GROUP_LABEL = {
    "substitute": "Blocked, substituted",
    "escalate": "Blocked, escalated",
    "unblocked": "No blocker",
}


def validate(root: Path, final: dict, p1: dict) -> dict:
    ids = set(json.loads((root / M03 / "validation_sample.json").read_text())["item_ids"])
    out_dir = root / WORK / "validation" / "output"
    vals = {v: read_codes(root, [out_dir / f"validator_{v}.jsonl"], ids)[0] for v in VALIDATORS}
    ref = majority(*vals.values())
    items = load_items(root)
    base = {i: baseline(items[i]) for i in ids}
    scored = [a for a in ATTRIBUTES if a in POSITIVE]
    scores = {
        a: {
            "final": binary_kappa(ref, final, a),
            "pass1": binary_kappa(ref, p1, a),
            "baseline": binary_kappa(ref, base, a) if a == "blocker" else None,
        }
        for a in scored
    }
    pairs = [("A", "B"), ("A", "C"), ("B", "C")]
    return {
        "n": len(ids),
        "scores": scores,
        "decision": {a: decide(scores[a]) for a in scored},
        "validator_kappa": {
            a: {f"{x}-{y}": binary_kappa(vals[x], vals[y], a)["kappa"] for x, y in pairs}
            for a in scored
        },
    }


def decide(s: dict) -> str:
    f, b = s["final"], s["baseline"]
    if f["reference_positive"] < MIN_POSITIVES:
        return "not validated (descriptive only)"
    k = f["kappa"]
    if k is None or k < KAPPA_CAUTION:
        return "not used"
    if k >= KAPPA_USE and (b is None or b["kappa"] is None or k > b["kappa"]):
        return "used"
    return "used with error rates"


def group_of(code: dict) -> str | None:
    if code["blocker"] == "no":
        return "unblocked"
    if code["blocker"] != "yes":
        return None
    return {"substitute": "substitute", "both": "substitute", "escalate": "escalate"}.get(
        code["response"]
    )


def composition(final: dict, items: dict) -> dict:
    def mix(ids: list[str]) -> dict:
        out: Counter = Counter()
        for i in ids:
            c = final[i]
            if c["blocker"] == "no":
                out["no blocker"] += 1
            elif c["blocker"] != "yes":
                out["blocker unclear"] += 1
            else:
                out[f"blocker, {c['response']}"] += 1
        return {"n": len(ids), **out}

    ids = sorted(final)
    early = [i for i in ids if date.fromisoformat(items[i]["onset_day"]) < PERMA_CU]
    blocked = [i for i in ids if final[i]["blocker"] == "yes"]
    return {
        "all": mix(ids),
        "before_2026_03_24": mix(early),
        "after_2026_03_24": mix([i for i in ids if i not in set(early)]),
        "blocker_type": dict(Counter(final[i]["blocker_type"] for i in blocked)),
        "drift_is_fallback": dict(Counter(final[i]["drift_is_fallback"] for i in blocked)),
        "blocker_cleared": dict(Counter(final[i]["blocker_cleared"] for i in blocked)),
    }


def blocker_share(final: dict, strict: dict, lenient: dict, runs: dict) -> dict:
    ids = sorted(final)
    y = np.array([float(final[i]["blocker"] == "yes") for i in ids])
    goals = codes(np.array([runs[i]["goal"] for i in ids]))[0]
    lo, hi = fe.ci(fe.cluster_draws(goals, lambda idx: np.array([y[idx].mean()])))
    return {
        "n": len(ids),
        "estimate": float(y.mean()),
        "ci": [float(lo[0]), float(hi[0])],
        "strict": float(np.mean([strict[i] for i in ids])),
        "lenient": float(np.mean([lenient[i] for i in ids])),
    }


def drift_after(final: dict, runs: dict) -> dict:
    rows = []
    for i, c in final.items():
        g, r = group_of(c), runs[i]
        k = next(j for j, ch in enumerate(r["trajectory"]) if flagged(ch, "drift"))
        for ch in r["trajectory"][k + 1 :] if g else ():
            rows.append((g, r["agent_id"], r["goal"], float(flagged(ch, "drift"))))
    g = np.array([x[0] for x in rows])
    y = np.array([x[3] for x in rows])[:, None]
    x = np.column_stack([(g == k).astype(float) for k in GROUPS[:2]])
    agents = codes(np.array([x[1] for x in rows]))[0]
    goals = codes(np.array([x[2] for x in rows]))[0]

    def stat(idx: np.ndarray) -> np.ndarray:
        raw = [y[idx][g[idx] == k].mean() if (g[idx] == k).any() else np.nan for k in GROUPS]
        b = fe.within(y[idx], x[idx], agents[idx])[0][:, 0]
        return np.array([*raw, *b])

    names = (*GROUPS, "substitute_minus_unblocked_agent_fe", "escalate_minus_unblocked_agent_fe")
    point = stat(np.arange(len(rows)))
    return {
        "n_days": {k: int((g == k).sum()) for k in GROUPS},
        "n_onsets": {k: sum(group_of(c) == k for c in final.values()) for k in GROUPS},
        **estimates(names, point, fe.cluster_draws(goals, stat)),
    }


def after_clearing(final: dict) -> dict:
    vals = Counter(
        c["after_clear"]
        for c in final.values()
        if c["drift_is_fallback"] == "yes" and c["blocker_cleared"] == "yes"
    )
    n = vals["kept"] + vals["returned"]
    return {
        **dict(vals),
        "share_kept": vals["kept"] / n if n else None,
        "share_kept_ci": exact_ci(vals["kept"], n) if n else None,
    }


def plot(result: dict) -> Figure:
    fig, axes = style.panels(
        1,
        3,
        size=(14, 5.0),
        left=0.04,
        layout=style.Layout(True, True),
        gridspec_kw={"width_ratios": [0.8, 1.2, 0.8], "wspace": 0.45},
    )
    ax = axes[0]
    mix = result["composition"]["all"]
    parts = [
        ("no blocker", style.GREY),
        ("blocker, escalate", "#8FB9B4"),
        ("blocker, neither", "#C8DCD9"),
        ("blocker, both", "#4E9D94"),
        ("blocker, substitute", style.TEAL),
    ]
    bottom = 0.0
    for key, colour in parts:
        v = mix.get(key, 0) / mix["n"]
        ax.bar(0, v, bottom=bottom, width=0.5, color=colour, lw=0)
        if v >= 0.04:
            label = key.replace("blocker, ", "Blocked, ").capitalize()
            ax.text(0.3, bottom + v / 2, label, va="center", fontsize=11, color=style.MUTED)
        bottom += v
    ax.set_xlim(-0.4, 1.3)
    ax.set_xticks([])
    ax.set_ylim(0, 1)
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="x", visible=False)
    ax.set_title(f"First drift onsets ({mix['n']})", loc="left", fontsize=13, weight="demibold")
    ax = axes[1]
    d = result["drift_after"]
    for y, k in enumerate(reversed(GROUPS)):
        e = d[k]
        if e["estimate"] is None:
            continue
        colour = style.GREY if k == "unblocked" else style.TEAL
        face = "white" if k == "escalate" else colour
        ax.plot(e["ci"], [y, y], color=colour, lw=2.4, alpha=0.4, solid_capstyle="round")
        ax.scatter(e["estimate"], y, s=70, color=face, edgecolor=colour, lw=1.8, zorder=3)
    labels = [f"{GROUP_LABEL[k]} ({d['n_onsets'][k]})" for k in reversed(GROUPS)]
    ax.set_yticks(range(len(GROUPS)), labels)
    ax.set_xlim(0, 1)
    ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="y", visible=False)
    ax.set_title("Later days of the run still drifting", loc="left", fontsize=13, weight="demibold")
    ax = axes[2]
    a = result["after_clearing"]
    for j, (key, colour) in enumerate((("kept", style.TEAL), ("returned", style.GREY))):
        ax.bar(j, a.get(key, 0), width=0.55, color=colour, lw=0)
    ax.set_xticks([0, 1], ["Kept the\nfallback", "Returned\nto the goal"])
    ax.grid(axis="x", visible=False)
    ax.set_title("After the blocker cleared", loc="left", fontsize=13, weight="demibold")
    style.header(
        fig,
        "When a blocker forces a fallback",
        "Drift onsets coded for an outside blocker in the records before them, and what followed",
    )
    style.key(
        fig,
        [
            ("filled", style.TEAL, "Blocked onsets"),
            ("filled", style.GREY, "Unblocked onsets"),
            ("line", style.TEAL, "95% CI"),
        ],
    )
    return fig


def run(con: duckdb.DuckDBPyConnection, root: Path) -> tuple[dict, dict[str, Figure]]:
    items = load_items(root)
    ids = set(items)
    p1, c1 = read_codes(root, pass_paths(root, 1), ids)
    p2, c2 = read_codes(root, pass_paths(root, 2), ids)
    dis = disagreements(p1, p2)
    p3, c3 = read_codes(root, pass_paths(root, 3), dis)
    final = majority(p1, p2, p3)
    strict = {i: p1[i]["blocker"] == p2[i]["blocker"] == "yes" for i in ids}
    lenient = {i: "yes" in (p1[i]["blocker"], p2[i]["blocker"]) for i in ids}
    runs = {r["run_id"]: r for r in load_runs(con)}
    result = {
        "n_items": len(ids),
        "n_third_reads": len(dis),
        "pass_kappa": {a: binary_kappa(p1, p2, a)["kappa"] for a in ATTRIBUTES if a in POSITIVE},
        "citations": {"pass1": c1, "pass2": c2, "pass3": c3},
        "validation": validate(root, final, p1),
        "blocker_share": blocker_share(final, strict, lenient, runs),
        "composition": composition(final, items),
        "drift_after": drift_after(final, runs),
        "after_clearing": after_clearing(final),
    }
    (root / M03 / "final_codes.json").write_text(json.dumps(final, indent=1, sort_keys=True) + "\n")
    return result, {"fig": plot(result)}
