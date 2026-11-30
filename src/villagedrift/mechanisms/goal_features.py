"""T06: drift and gaming by goal feature (three Codex labellers, majority vote; frozen codebook in
`mechanisms/T06-goal-features/codebook.md`). See that directory's README.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

import duckdb
import jsonschema
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from villagedrift.mechanisms import fe, style
from villagedrift.mechanisms.confounds import in_override_window
from villagedrift.mechanisms.frame import FLAG_KINDS, Frame, codes

T06 = Path("mechanisms") / "T06-goal-features"
WORK = Path("data") / "derived" / "mechanisms"  # goal texts and raw labeller output: not in git
GOALS = WORK / "goals.jsonl"
LABEL_FILES = [WORK / f"goal_labels_{i}.jsonl" for i in (1, 2, 3)]
SPOT_CHECK = WORK / "t06_spot_check.md"
KICKOFF_CHARS = 2500
FEATURES = {
    "metric_source": ("external", "self_reported", "none"),
    "interaction": ("competitive", "collaborative", "independent"),
    "concreteness": ("concrete", "open_ended"),
    "needs_outside_humans": ("yes", "no"),
    "individual_goal": ("yes", "no"),  # by code: an `agent:` goal key
}
UNRESOLVED = "unresolved"
MIN_GOALS = 5  # levels with fewer goals are reported, not tested
SPOT_N = 15
SPOT_SALT = "m06-check:"
PREDICTIONS = {  # Nikhil's: (feature, kind, higher level, lower level)
    "gaming_self_reported_vs_external": ("metric_source", "gaming", "self_reported", "external"),
    "drift_open_ended_vs_concrete": ("concreteness", "drift", "open_ended", "concrete"),
}


def goal_id(goal_key: str) -> str:
    return hashlib.sha256(goal_key.encode()).hexdigest()[:10]


def build_goals_file(root: Path) -> Path:
    """The labellers' input: goal texts and the most common kickoff per goal key."""
    con = duckdb.connect()
    con.execute(
        f"CREATE VIEW agent_days AS SELECT * FROM "
        f"read_parquet('{root / 'data/derived/census/agent_days.parquet'}')"
    )
    con.execute(
        f"CREATE VIEW s AS SELECT * FROM "
        f"read_parquet('{root / 'data/derived/main-village/spec_assignments.parquet'}')"
    )
    rows = con.execute(
        """WITH k AS (
          SELECT goal_key, any_value(village_goal) vg, any_value(agent_goal_name) an,
                 any_value(agent_goal_description) ad, count(*) n_days,
                 count(DISTINCT agent_id) n_agents, min(day) d0, max(day) d1
          FROM agent_days GROUP BY 1),
        kick AS (
          SELECT a.goal_key, s.kickoff_text, count(*) n
          FROM agent_days a JOIN s ON s.agent_id = a.agent_id AND s.day_pt = a.day
          WHERE s.kickoff_text IS NOT NULL GROUP BY 1, 2)
        SELECT k.*, (SELECT kickoff_text FROM kick WHERE kick.goal_key = k.goal_key
                     ORDER BY n DESC, kickoff_text LIMIT 1)
        FROM k ORDER BY d0, goal_key"""
    ).fetchall()
    out = root / GOALS
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as f:
        for gk, vg, an, ad, n, na, d0, d1, kick in rows:
            f.write(
                json.dumps(
                    {
                        "goal_id": goal_id(gk),
                        "goal_key": gk,
                        "village_goal": vg,
                        "agent_goal_name": an,
                        "agent_goal_description": ad,
                        "kickoff_excerpt": (kick or "")[:KICKOFF_CHARS],
                        "n_days": n,
                        "n_agents": na,
                        "first_day": str(d0),
                        "last_day": str(d1),
                    }
                )
                + "\n"
            )
    return out


# ---- labels -------------------------------------------------------------------------


def read_labels(root: Path) -> list[dict[str, dict]]:
    schema = json.loads((root / T06 / "labels.schema.json").read_text())
    goals = {json.loads(line)["goal_id"] for line in (root / GOALS).read_text().splitlines()}
    out = []
    for path in LABEL_FILES:
        rows = [json.loads(line) for line in (root / path).read_text().splitlines() if line]
        for r in rows:
            jsonschema.validate(r, schema)
        by_id = {r["goal_id"]: r for r in rows}
        if set(by_id) != goals or len(rows) != len(goals):
            raise ValueError(f"{path}: goal ids do not match the input")
        out.append(by_id)
    return out


def fleiss_kappa(ratings: list[list[str]], categories: tuple[str, ...]) -> float:
    """Fleiss' kappa for items each rated by the same number of raters."""
    n = len(ratings[0])
    counts = np.array([[r.count(c) for c in categories] for r in ratings], dtype=float)
    p_item = ((counts * (counts - 1)).sum(axis=1)) / (n * (n - 1))
    p_cat = counts.sum(axis=0) / counts.sum()
    pe = (p_cat**2).sum()
    return float((p_item.mean() - pe) / (1 - pe)) if pe < 1 else 1.0


def combine(labellers: list[dict[str, dict]]) -> dict:
    ids = sorted(labellers[0])
    labelled = [f for f in FEATURES if f != "individual_goal"]
    majority, agreement = {}, {}
    for f in labelled:
        ratings = [[lab[g][f] for lab in labellers] for g in ids]
        agreement[f] = {
            "fleiss_kappa": fleiss_kappa(ratings, FEATURES[f]),
            "unanimous": sum(len(set(r)) == 1 for r in ratings),
            "three_way_split": sum(len(set(r)) == len(r) for r in ratings),
        }
        for g, r in zip(ids, ratings, strict=True):
            value, k = Counter(r).most_common(1)[0]
            majority.setdefault(g, {})[f] = value if k > 1 else UNRESOLVED
    return {
        "labels": majority,
        "agreement": agreement,
        "per_labeller": {g: [{f: lab[g][f] for f in labelled} for lab in labellers] for g in ids},
    }


# ---- rates by feature ---------------------------------------------------------------


def feature_columns(fr: Frame, labels: dict[str, dict]) -> dict[str, np.ndarray]:
    ids = np.array([goal_id(g) for g in fr.goal_key])
    cols = {f: np.array([labels[i][f] for i in ids]) for f in FEATURES if f != "individual_goal"}
    cols["individual_goal"] = np.where(np.char.startswith(fr.goal_key, "agent:"), "yes", "no")
    return cols


def level_rates(fr: Frame, cols: dict[str, np.ndarray]) -> dict:
    """Per feature level: raw rate and model-adjusted rate (overall + centred level effect from
    flag ~ level + model), goal-cluster bootstrap CIs; and the two predicted contrasts."""
    y = np.column_stack([fr.flags[k] for k in FLAG_KINDS])
    model_codes, _ = codes(fr.model)
    goal_codes, _ = codes(fr.goal_key)
    overall = y.mean(axis=0)
    out = {}
    for f, levels in FEATURES.items():
        col = cols[f]
        ok = col != UNRESOLVED
        lv = np.array([levels.index(v) if v in levels else -1 for v in col])

        def stat(idx: np.ndarray, lv=lv, ok=ok, levels=levels) -> np.ndarray:
            idx = idx[ok[idx]]
            x = np.eye(len(levels))[lv[idx]]
            coef, varies = fe.within(y[idx], x, model_codes[idx])
            w = np.where(varies, x.sum(axis=0), 0.0)
            adj = coef - np.nansum(coef * w[:, None], axis=0) / w.sum()
            raw = np.array(
                [
                    y[idx][lv[idx] == j].mean(axis=0)
                    if (lv[idx] == j).any()
                    else np.full(y.shape[1], np.nan)
                    for j in range(len(levels))
                ]
            )
            return np.stack([raw, adj])  # (raw/adjusted, level, kind)

        point = stat(np.arange(len(fr)))
        lo, hi = fe.ci(fe.cluster_draws(goal_codes, stat))
        out[f] = {}
        for j, level in enumerate(levels):
            in_level = ok & (lv == j)
            out[f][level] = {
                "n_goals": int(len(np.unique(fr.goal_key[in_level]))),
                "n_days": int(in_level.sum()),
                **{
                    k: {
                        "raw": _f(point[0, j, kj]),
                        "raw_ci": [_f(lo[0, j, kj]), _f(hi[0, j, kj])],
                        "adjusted": _f(overall[kj] + point[1, j, kj]),
                        "adjusted_ci": [
                            _f(overall[kj] + lo[1, j, kj]),
                            _f(overall[kj] + hi[1, j, kj]),
                        ],
                    }
                    for kj, k in enumerate(FLAG_KINDS)
                },
            }
        out[f]["unresolved_days"] = int((~ok).sum())
    return out


def contrasts(fr: Frame, cols: dict[str, np.ndarray]) -> dict:
    """The predicted contrasts, model-adjusted, each alone and with all features together."""
    y = np.column_stack([fr.flags[k] for k in FLAG_KINDS])
    model_codes, _ = codes(fr.model)
    goal_codes, _ = codes(fr.goal_key)
    ok = np.all([c != UNRESOLVED for c in cols.values()], axis=0)
    dummies = {f: {lv: (cols[f] == lv).astype(float) for lv in FEATURES[f]} for f in FEATURES}

    def design(joint: bool, name: str) -> list[np.ndarray]:
        f, _kind, hi_lv, lo_lv = PREDICTIONS[name]
        base = [dummies[f][hi_lv] - dummies[f][lo_lv]]  # +1 high, -1 low, 0 other levels
        others = [dummies[g][lv] for g in FEATURES if g != f for lv in FEATURES[g][1:]]
        rest = [dummies[f][lv] for lv in FEATURES[f] if lv not in (hi_lv, lo_lv)]
        return base + rest + (others if joint else [])

    def stat(idx: np.ndarray) -> np.ndarray:
        idx = idx[ok[idx]]
        res = []
        for name, prediction in PREDICTIONS.items():
            kj = FLAG_KINDS.index(prediction[1])
            for joint in (False, True):
                x = np.column_stack(design(joint, name))[idx]
                coef, _ = fe.within(y[idx][:, [kj]], x, model_codes[idx])
                res.append(2 * coef[0, 0])  # contrast high - low (coded +1/-1)
        return np.array(res)

    point = stat(np.arange(len(fr)))
    lo, hi = fe.ci(fe.cluster_draws(goal_codes, stat))
    out, i = {}, 0
    for name in PREDICTIONS:
        out[name] = {}
        for spec in ("alone", "all_features"):
            out[name][spec] = {
                "difference": float(point[i]),
                "ci": [float(lo[i]), float(hi[i])],
                "supported": bool(point[i] > 0 and lo[i] > 0),
            }
            i += 1
    return out


def _f(x: float) -> float | None:
    return None if np.isnan(x) else float(x)


# ---- spot check and figure ----------------------------------------------------------


def spot_check(root: Path, combined: dict) -> list[str]:
    goals = [json.loads(line) for line in (root / GOALS).read_text().splitlines()]
    goals.sort(key=lambda g: hashlib.sha256(f"{SPOT_SALT}{g['goal_id']}".encode()).hexdigest())
    picked = goals[:SPOT_N]
    lines = ["# T06 spot check (Nikhil): are the majority labels right?", ""]
    for g in picked:
        lab = combined["labels"][g["goal_id"]]
        lines += [
            f"## {g['goal_id']}",
            f"- Village goal: {g['village_goal']}",
            f"- Agent goal: {g['agent_goal_name'] or '-'}: {g['agent_goal_description'] or ''}",
            "- Labels: " + ", ".join(f"{k} = {v}" for k, v in lab.items()),
            "- Right? (yes / no + which feature):",
            "",
        ]
    (root / SPOT_CHECK).write_text("\n".join(lines))
    return [g["goal_id"] for g in picked]


def plot(result: dict) -> Figure:
    rows = [(f, lv) for f in FEATURES for lv in FEATURES[f]]
    names = {
        "metric_source": "Success counted by",
        "interaction": "Agents are",
        "concreteness": "Goal is",
        "needs_outside_humans": "Needs outside humans",
        "individual_goal": "Individual goal",
    }
    pretty = {
        "external": "an outside system",
        "self_reported": "the agents",
        "none": "no count",
        "open_ended": "open-ended",
        "yes": "yes",
        "no": "no",
    }
    fig, axes = style.panels(
        1,
        2,
        size=(12, 0.42 * len(rows) + 2.8),
        sharey=True,
        left=0.27,
        layout=style.Layout(True, True),
        gridspec_kw={"wspace": 0.1},
    )
    ys = np.arange(len(rows))[::-1].astype(float)
    shift, prev = 0.0, None
    for i, (f, _) in enumerate(rows):  # gap between features
        if prev is not None and f != prev:
            shift += 0.6
        ys[i] -= shift
        prev = f
    feats = result["levels"]
    for ax, kind in zip(axes, FLAG_KINDS, strict=True):
        colour = style.KIND_COLOUR[kind]
        for y, (f, lv) in zip(ys, rows, strict=True):
            r = feats[f][lv]
            if r[kind]["adjusted"] is None:
                continue
            tested = r["n_goals"] >= MIN_GOALS
            ax.plot(
                r[kind]["adjusted_ci"],
                [y, y],
                color=colour,
                lw=2.4,
                alpha=0.3,
                solid_capstyle="round",
            )
            ax.scatter(r[kind]["raw"], y, s=22, color=style.GREY, lw=0, zorder=3)
            ax.scatter(
                r[kind]["adjusted"],
                y,
                s=56,
                zorder=4,
                lw=1.6,
                edgecolor=colour,
                facecolor=colour if tested else "white",
            )
        ax.set_xlim(0, 0.9)
        ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
        ax.grid(axis="y", visible=False)
        ax.set_title(kind.capitalize(), loc="left", color=colour, fontsize=15, weight="demibold")
    labels = []
    for f, lv in rows:
        first = lv == FEATURES[f][0]
        head = f"{names[f]}:  " if first else ""
        labels.append(f"{head}{pretty.get(lv, lv)}  ({feats[f][lv]['n_goals']})")
    axes[0].set_yticks(ys, labels, fontsize=11)
    style.header(
        fig,
        "Drift and gaming by kind of goal",
        "Share of agent-days, same mix of models (95% CI); goals per level in brackets",
    )
    style.key(
        fig,
        [
            ("dot", style.GREY, "As labelled"),
            ("filled", style.MUTED, "Same mix of models"),
            ("hollow", style.MUTED, f"Fewer than {MIN_GOALS} goals"),
        ],
    )
    return fig


def run(fr: Frame, root: Path) -> tuple[dict, dict[str, Figure]]:
    combined = combine(read_labels(root))
    (root / T06 / "goal_labels.json").write_text(
        json.dumps(
            {"labels": combined["labels"], "per_labeller": combined["per_labeller"]},
            indent=1,
            sort_keys=True,
        )
        + "\n"
    )
    fr = fr.standard_harness()
    cols = feature_columns(fr, combined["labels"])
    no_override = np.array([not in_override_window(d) for d in fr.day.astype(object)])
    fr_s = fr.subset(no_override)
    result = {
        "n_days": len(fr),
        "agreement": combined["agreement"],
        "levels": level_rates(fr, cols),
        "predictions": contrasts(fr, cols),
        "predictions_without_override_windows": contrasts(
            fr_s, feature_columns(fr_s, combined["labels"])
        ),
        "spot_check_goal_ids": spot_check(root, combined),
    }
    return result, {"fig": plot(result)}
