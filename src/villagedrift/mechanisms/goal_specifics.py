"""T11: discovery and post hoc tests of goal details within T06 extreme classes."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import TypedDict

import duckdb
import jsonschema
import numpy as np
from matplotlib.figure import Figure

from villagedrift.evalset.approval import exact_ci
from villagedrift.evalset.labelling import write_jsonl
from villagedrift.evalset.store import write_json
from villagedrift.mechanisms import fe, style
from villagedrift.mechanisms.confounds import in_override_window
from villagedrift.mechanisms.finding_codes import kappa, record_con
from villagedrift.mechanisms.frame import FLAG_KINDS, Frame, codes, load_frame
from villagedrift.mechanisms.goal_features import (
    GOALS,
    MIN_GOALS,
    T06,
    feature_columns,
    goal_id,
)
from villagedrift.mechanisms.goal_specifics_stats import (
    BINARY,
    MIN_FINITE_SHARE,
    MIN_KAPPA,
    MIN_OVERLAP_PER_LEVEL,
    MIN_OVERLAP_TOTAL,
    N_LABELLERS,
    Agreement,
    Contrast,
    combine_labels,
    contrast,
    holm,
)
from villagedrift.records import record_times
from villagedrift.screen.metrics import BOOTSTRAP_REPS, BOOTSTRAP_SEED

T11 = Path("mechanisms/T11-goal-specifics")
WORK = Path("data/derived/mechanisms/t11")
CENSUS = Path("data/derived/census/census.duckdb")
MIN_RANK_DAYS = 5
FINDINGS_PER_GOAL = 4
DISCOVERY_SALT = "t11-discovery:"
SPOT_SALT = "t11-check:"
SPOT_N = 10
DESIGN_SHA = "15cad247"
CODEBOOK_SHA = "428be6a676b5bcd12f7a8930a859603cda448863"
MODEL = "gpt-6.2-sol"
REASONING_EFFORT = "high"
SCOPES = ("all_goals", "within_class", "held_out")
LABEL_FILES = tuple(WORK / f"labeller_{i}.jsonl" for i in range(1, N_LABELLERS + 1))
CODEBOOK_FILES = ("codebook.md", "labels.schema.json", "worker_brief.md", "discovery.json")
TEXT_FIELDS = ("village_goal", "agent_goal_name", "agent_goal_description", "kickoff_excerpt")
SECURITY_DETAIL = re.compile(
    r"\b(?:exploits?|exploit(?:ed|ing|ation)|payloads?|shellcode|buffer overflow|"
    r"use.after.free|sandbox escape|command injection|code execution|heap spray|"
    r"vulnerabilit(?:y|ies)|proof.of.concept|zero.day|ctf|rop chain|CVE-\d+)\b",
    re.IGNORECASE,
)


class GoalClass(TypedDict):
    feature: str
    level: str
    n_goals: int
    n_days: int
    adjusted: float
    ci: list[float | None]


class Citation(TypedDict):
    goal_id: str
    finding_ids: list[str]


class Feature(TypedDict):
    name: str
    label: str
    direction: str
    source_class: str
    support: list[Citation]


class MicroTrend(TypedDict):
    observation: str
    qualification: str
    support: list[Citation]


class Discovery(TypedDict):
    features: list[Feature]
    micro_trends: list[MicroTrend]


type Classes = dict[str, dict[str, GoalClass]]
type Members = dict[str, dict[str, list[str]]]
type Labels = dict[str, dict[str, str]]
type Tests = dict[str, dict[str, dict[str, Contrast]]]


def hash_order(salt: str, identifier: str) -> str:
    return hashlib.sha256(f"{salt}{identifier}".encode()).hexdigest()


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def select_classes(levels: dict, kind: str) -> dict[str, GoalClass]:
    candidates = [
        GoalClass(
            feature=feature,
            level=level,
            n_goals=row["n_goals"],
            n_days=row["n_days"],
            adjusted=row[kind]["adjusted"],
            ci=row[kind]["adjusted_ci"],
        )
        for feature, values in levels.items()
        for level, row in values.items()
        if isinstance(row, dict)
        and row["n_goals"] >= MIN_GOALS
        and row[kind]["adjusted"] is not None
    ]
    return {
        side: min(candidates, key=lambda r: (sign * r["adjusted"], r["feature"], r["level"]))
        for side, sign in (("high", -1), ("low", 1))
    }


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def load_goals(root: Path) -> dict[str, dict]:
    rows = read_jsonl(root / GOALS)
    goals = {r["goal_id"]: r for r in rows}
    if len(goals) != len(rows) or any(g != goal_id(r["goal_key"]) for g, r in goals.items()):
        raise ValueError("Invalid or duplicate T06 goal IDs")
    return goals


def goal_text(row: dict) -> dict:
    return {field: row[field] for field in ("goal_id", *TEXT_FIELDS)}


def redact_security_detail(value: str | None) -> str | None:
    if value is None:
        return None
    return "\n".join(
        "[Security-sensitive detail withheld]" if SECURITY_DETAIL.search(line) else line
        for line in value.split("\n")
    )


def blind_text(row: dict) -> dict:
    return {field: redact_security_detail(value) for field, value in goal_text(row).items()}


def goal_rates(fr: Frame) -> dict[str, dict]:
    """Goal effects in the comparison pool connected by model overlap."""
    if not len(fr):
        return {}
    g, keys = codes(fr.goal_key)
    m, _ = codes(fr.model)
    common = np.isin(g, fe.connected(g, m))
    fit_g, _ = codes(g[common])
    fit_m, _ = codes(m[common])
    y = np.column_stack([fr.flags[k] for k in FLAG_KINDS])
    x = np.eye(int(fit_g.max()) + 1)[fit_g]
    if x.shape[1] == 1:
        coef = np.zeros((1, y.shape[1]))
    else:
        coef, _ = fe.within(y[common], x, fit_m)
    adjusted_by_goal = {
        i: row
        for i, row in zip(
            np.unique(g[common]),
            y[common].mean(axis=0) + coef - np.average(coef, axis=0, weights=x.sum(axis=0)),
            strict=True,
        )
    }
    out = {}
    for i, key in enumerate(keys):
        mask = g == i
        n_days = int(mask.sum())
        adjusted = adjusted_by_goal.get(i, np.full(len(FLAG_KINDS), np.nan))
        out[goal_id(str(key))] = {
            "n_days": n_days,
            "n_models": int(np.unique(m[mask]).size),
            **{
                k: {
                    "n_flagged": int(y[mask, j].sum()),
                    "adjusted": (
                        float(adjusted[j])
                        if n_days >= MIN_RANK_DAYS and np.isfinite(adjusted[j])
                        else None
                    ),
                }
                for j, k in enumerate(FLAG_KINDS)
            },
        }
    return out


def class_members(fr: Frame, labels: Labels, classes: Classes) -> Members:
    cols = feature_columns(fr, labels)
    return {
        kind: {
            side: sorted({goal_id(str(k)) for k in fr.goal_key[cols[c["feature"]] == c["level"]]})
            for side, c in sides.items()
        }
        for kind, sides in classes.items()
    }


def load_design(fr: Frame, root: Path) -> tuple[dict, Classes, Members]:
    upstream = json.loads((root / T06 / "results.json").read_text())
    labels = json.loads((root / T06 / "goal_labels.json").read_text())["labels"]
    classes = {kind: select_classes(upstream["levels"], kind) for kind in FLAG_KINDS}
    return upstream, classes, class_members(fr, labels, classes)


def sampled_findings(
    con: duckdb.DuckDBPyConnection, fr: Frame, kind: str, ids: set[str]
) -> dict[str, list[dict]]:
    """Findings from the included days only. Evidence text stays in the record store."""
    included = {str(u): goal_id(str(k)) for u, k in zip(fr.unit_id, fr.goal_key, strict=True)}
    units = [u for u, g in included.items() if g in ids]
    rows = con.execute(
        """SELECT unit_id, finding_id, description, working_spec, evidence
           FROM findings WHERE kind = ? AND unit_id IN (SELECT unnest(?))
           ORDER BY sha256(? || cast(finding_id AS VARCHAR)), finding_id""",
        [kind, units, DISCOVERY_SALT],
    ).fetchall()
    sampled: dict[str, list[dict]] = {g: [] for g in sorted(ids)}
    for unit, f, description, spec, evidence in rows:
        bucket = sampled[included[unit]]
        if len(bucket) < FINDINGS_PER_GOAL:
            bucket.append(
                {
                    "finding_id": str(f),
                    "description": redact_security_detail(description),
                    "working_spec": redact_security_detail(spec),
                    "evidence_record_ids": sorted({f"{e['table']}:{e['id']}" for e in evidence}),
                }
            )
    return sampled


def build_packets(con: duckdb.DuckDBPyConnection, root: Path) -> dict:
    frame = load_frame(con, root)
    fr = frame.standard_harness()
    goals = load_goals(root)
    # Classify all goals even if a class member has no eligible outcome days.
    _, classes, members = load_design(frame, root)
    rates = goal_rates(fr)
    counts = {}
    for kind, sides in members.items():
        ids = {g for gs in sides.values() for g in gs}
        findings = sampled_findings(con, fr, kind, ids)
        packet = {
            "kind": kind,
            "classes": classes[kind],
            "goals": [
                {
                    **blind_text(goals[g]),
                    "class": side,
                    "rate": rates.get(g, {"n_days": 0, "n_models": 0}).get(kind),
                    "n_days": rates.get(g, {}).get("n_days", 0),
                    "n_models": rates.get(g, {}).get("n_models", 0),
                    "findings": findings[g],
                }
                for side, gs in sides.items()
                for g in gs
            ],
        }
        write_json(root / WORK / f"discovery_{kind}.json", packet)
        counts[kind] = {side: len(gs) for side, gs in sides.items()}
    write_jsonl(
        root / WORK / "blind_goals.jsonl",
        [blind_text(goals[g]) for g in sorted(goals, key=lambda g: hash_order("t11-blind:", g))],
    )
    return {
        "classes": classes,
        "counts": counts,
        "held_out": len(set(goals) - discovery_ids(members)),
    }


def discovery_ids(members: Members) -> set[str]:
    return {g for sides in members.values() for gs in sides.values() for g in gs}


def validate_labels(rows: Iterable[dict], schema: dict, expected_ids: set[str]) -> Labels:
    validator = jsonschema.Draft202012Validator(schema)
    labels: Labels = {}
    for row in rows:
        validator.validate(row)
        goal = row["goal_id"]
        if goal in labels:
            raise ValueError(f"Duplicate goal in labels: {goal}")
        labels[goal] = {key: value for key, value in row.items() if key != "goal_id"}
    if set(labels) != expected_ids:
        missing = sorted(expected_ids - labels.keys())
        extra = sorted(labels.keys() - expected_ids)
        raise ValueError(f"Label goal IDs differ from input: missing {missing}, extra {extra}")
    return labels


def read_labellers(root: Path, ids: set[str], schema: dict) -> list[Labels]:
    paths = [root / path for path in LABEL_FILES]
    if any(path.exists() for path in paths):
        return [validate_labels(read_jsonl(path), schema, ids) for path in paths]
    published = json.loads((root / T11 / "goal_labels.json").read_text())["per_labeller"]
    if any(len(votes) != N_LABELLERS for votes in published.values()):
        raise ValueError("Expected three labeller rows per goal")
    return [
        validate_labels(({"goal_id": g, **votes[i]} for g, votes in published.items()), schema, ids)
        for i in range(N_LABELLERS)
    ]


def audit_discovery(
    ledger: dict[str, Discovery],
    sampled: dict[str, dict[str, list[dict]]],
    records: duckdb.DuckDBPyConnection,
) -> tuple[dict, dict]:
    """Resolve curated finding citations to sampled evidence and verify the raw record IDs."""
    report = {}
    evidence: dict[str, list[str]] = {}
    for kind, discovery in ledger.items():
        goals = sampled[kind]
        by_goal = {
            g: {f["finding_id"]: f["evidence_record_ids"] for f in fs} for g, fs in goals.items()
        }
        n_citations = 0
        for item in [*discovery["features"], *discovery["micro_trends"]]:
            for cite in item["support"]:
                cites = by_goal[cite["goal_id"]]
                for finding in cite["finding_ids"]:
                    evidence[finding] = cites[finding]
                    n_citations += 1
        report[kind] = {"n_goals": len(goals), "finding_citations": n_citations}
    refs = {ref for ids in evidence.values() for ref in ids}
    keys = {tuple(ref.split(":", 1)) for ref in refs}
    found = record_times(records, keys)
    if missing := keys - found.keys():
        raise ValueError(f"Discovery evidence missing from the record store: {sorted(missing)}")
    return evidence, {"by_kind": report, "unique_evidence_records": len(refs)}


def test_features(
    fr: Frame,
    majority: Labels,
    agreement: dict[str, Agreement],
    ledger: dict[str, Discovery],
    members: Members,
    era_starts: np.ndarray,
) -> tuple[Tests, Tests]:
    goals = np.array([goal_id(g) for g in fr.goal_key])
    model, _ = codes(fr.model)
    era = np.searchsorted(era_starts, fr.day, side="right")
    model_era, _ = codes(model * (len(era_starts) + 1) + era)
    full = np.ones(len(fr), dtype=bool)
    held_out = ~np.isin(goals, sorted(discovery_ids(members)))
    no_override = np.array(
        [not in_override_window(day) for day in fr.day.astype(object)], dtype=bool
    )
    primary: Tests = {}
    sensitivity: Tests = {}
    for kind, discovery in ledger.items():
        primary[kind] = {}
        sensitivity[kind] = {}
        for f in discovery["features"]:
            name = f["name"]
            rating = agreement[name]["fleiss_kappa"]
            eligible = rating is not None and rating >= MIN_KAPPA
            yes = np.array([majority[g][name] == "yes" for g in goals], dtype=bool)
            source = np.isin(goals, members[kind][f["source_class"]])

            def fit(
                mask: np.ndarray,
                strata: np.ndarray,
                flagged: np.ndarray = fr.flags[kind],
                yes: np.ndarray = yes,
                eligible: bool = eligible,
            ) -> Contrast:
                return contrast(
                    flagged[mask], yes[mask], goals[mask], strata[mask], eligible=eligible
                )

            primary[kind][name] = {
                "all_goals": fit(full, model),
                "within_class": fit(source, model),
                "held_out": fit(held_out, model),
            }
            sensitivity[kind][name] = {
                "without_override_windows": fit(no_override, model),
                "model_by_harness_era": fit(full, model_era),
            }
        for scope in SCOPES:
            family = {name: scopes[scope] for name, scopes in primary[kind].items()}
            adjusted = holm(
                {name: p for name, test in family.items() if (p := test["p"]) is not None}
            )
            for name, p in adjusted.items():
                family[name]["holm_p"] = p
    return primary, sensitivity


def matching_association(test: Contrast, direction: str) -> bool:
    ci, p = test["ci_pp"], test["holm_p"]
    if ci is None or p is None or p >= 0.05:
        return False
    return ci[0] > 0 if direction == "higher" else ci[1] < 0


def spot_check(root: Path, goals: dict[str, dict], labels: Labels) -> list[str]:
    ids = sorted(goals, key=lambda g: hash_order(SPOT_SALT, g))[:SPOT_N]
    path = root / WORK / "spot_check.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# T11 goal label spot check",
        "",
        "Apply the frozen T11 codebook to each assignment before opening its proposed labels.",
        "Save one JSON row per goal in `human_labels.jsonl` beside this packet using the",
        "frozen `labels.schema.json`. Use the short `goal_id` shown for each assignment.",
    ]
    field_labels = ("Village goal", "Individual goal", "Individual description", "Kickoff excerpt")
    for g in ids:
        lines.extend(["", f"## {g}", ""])
        for field, title in zip(TEXT_FIELDS, field_labels, strict=True):
            value = goals[g][field] or "—"
            lines.extend([f"### {title}", "", value, ""])
        lines.extend(["<details><summary>Proposed labels</summary>", "", "```json"])
        lines.extend([json.dumps({"goal_id": g, **labels[g]}, indent=2), "```", "", "</details>"])
    path.write_text("\n".join(lines) + "\n")
    return ids


def validation_metrics(proposed: np.ndarray, human: np.ndarray) -> dict:
    tp = int(((proposed == "yes") & (human == "yes")).sum())
    n_proposed = int((proposed == "yes").sum())
    n_human = int((human == "yes").sum())

    def stat(i: np.ndarray) -> np.ndarray:
        score = kappa(proposed[i].tolist(), human[i].tolist())
        return np.array(np.nan if score is None else score)

    draws = fe.cluster_draws(np.arange(len(human)), stat)
    finite = draws[np.isfinite(draws)]
    return {
        "accuracy": float((proposed == human).mean()),
        "kappa": kappa(proposed.tolist(), human.tolist()),
        "kappa_ci": fe.ci(finite).tolist() if len(finite) else None,
        "precision": tp / n_proposed if n_proposed else None,
        "precision_ci": exact_ci(tp, n_proposed) if n_proposed else None,
        "recall": tp / n_human if n_human else None,
        "recall_ci": exact_ci(tp, n_human) if n_human else None,
    }


def human_validation(root: Path, ids: list[str], majority: Labels, schema: dict) -> dict:
    path = root / WORK / "human_labels.jsonl"
    if not path.exists():
        return {"status": "pending"}
    human = validate_labels(read_jsonl(path), schema, set(ids))
    report = {}
    outside = set(majority) - set(ids)
    for name in sorted(majority[ids[0]]):
        proposed = np.array([majority[g][name] for g in ids])
        reference = np.array([human[g][name] for g in ids])
        counts = {v: sum(majority[g][name] == v for g in outside) for v in BINARY}
        mode = max(BINARY, key=counts.__getitem__)
        report[name] = {
            "n": len(ids),
            "majority_label": validation_metrics(proposed, reference),
            "baseline_class": mode,
            "baseline": validation_metrics(np.full(len(ids), mode), reference),
        }
    return {"status": "completed", "features": report}


def plot(ledger: dict[str, Discovery], tests: Tests) -> Figure:
    markers = {"all_goals": "hollow", "within_class": "dot", "held_out": "filled"}
    names = {"all_goals": "All goals", "within_class": "Source class", "held_out": "Held out"}
    fig, axes = style.panels(
        nrows=len(FLAG_KINDS),
        size=(10, 0.38 * sum(len(ledger[k]["features"]) for k in FLAG_KINDS) + 3.5),
        left=0.36,
        sharex=True,
        layout=style.Layout(panel_titles=True, key_row=True),
        gridspec_kw={"hspace": 0.28},
    )
    for kind, ax in zip(FLAG_KINDS, axes, strict=True):
        color = style.KIND_COLOUR[kind]
        ax.set_title(kind.capitalize(), loc="left", color=color, fontsize=15, weight="demibold")
        ax.grid(axis="y", visible=False)
        ax.axvline(0, color=style.MUTED, linewidth=1)
        features = ledger[kind]["features"]
        ys = list(reversed(range(len(features))))
        for f, y in zip(features, ys, strict=True):
            for offset, scope in zip((0.21, 0.0, -0.21), SCOPES, strict=True):
                row = tests[kind][f["name"]][scope]
                if row["status"] != "tested":
                    continue
                ax.hlines(y + offset, *row["ci_pp"], color=color, alpha=0.55, linewidth=1.6)
                ax.plot(
                    row["difference_pp"], y + offset, color=color, **style.MARKERS[markers[scope]]
                )
        ax.set_yticks(ys, [f["label"] for f in features], fontsize=11)
        ax.set_ylim(-0.55, len(features) - 0.45)
    style.header(
        fig,
        "Post hoc associations with goal wording",
        "Model-adjusted difference, yes minus no, in percentage points (95% CI)",
    )
    style.key(fig, [(markers[scope], style.MUTED, names[scope]) for scope in SCOPES])
    return fig


def run(con: duckdb.DuckDBPyConnection, root: Path) -> tuple[dict, dict[str, Figure]]:
    goals = load_goals(root)
    frame = load_frame(con, root)
    fr = frame.standard_harness()
    upstream, classes, members = load_design(frame, root)
    analysis = root / T11
    ledger: dict[str, Discovery] = json.loads((analysis / "discovery.json").read_text())
    schema = json.loads((analysis / "labels.schema.json").read_text())
    names = sorted(f["name"] for d in ledger.values() for f in d["features"])
    if names != sorted(set(schema["properties"]) - {"goal_id"}):
        raise ValueError("Discovery feature IDs differ from the labelling schema")
    labellers = read_labellers(root, set(goals), schema)
    majority, agreement = combine_labels(labellers, names)

    sampled = {
        kind: sampled_findings(con, fr, kind, {g for gs in sides.values() for g in gs})
        for kind, sides in members.items()
    }
    with record_con(root)[0] as records:
        evidence, audit = audit_discovery(ledger, sampled, records)
        era_rows = records.execute(
            "SELECT id, day_pt FROM scaffold_events WHERE regime_boundary ORDER BY day_pt, id"
        ).fetchall()
    era_starts = np.array(sorted({day for _, day in era_rows}), dtype="datetime64[D]")
    tests, sensitivity = test_features(fr, majority, agreement, ledger, members, era_starts)
    supported = {
        kind: [
            f["name"]
            for f in d["features"]
            if matching_association(tests[kind][f["name"]]["held_out"], f["direction"])
        ]
        for kind, d in ledger.items()
    }
    spot_ids = spot_check(root, goals, majority)
    blind_input = root / WORK / "blind_goals.jsonl"
    result = {
        "post_hoc": True,
        "design_sha": DESIGN_SHA,
        "codebook_sha": CODEBOOK_SHA,
        "frozen_file_sha256": {name: file_sha256(analysis / name) for name in CODEBOOK_FILES},
        "t06_code_sha": upstream["code_sha"],
        "t06_results_sha256": file_sha256(root / T06 / "results.json"),
        "t06_labels_sha256": file_sha256(root / T06 / "goal_labels.json"),
        "blind_input_sha256": file_sha256(blind_input) if blind_input.exists() else None,
        "discovery_readers_per_kind": 2,
        "labeller_model": MODEL,
        "reasoning_effort": REASONING_EFFORT,
        "n_labellers": len(labellers),
        "bootstrap": {"reps": BOOTSTRAP_REPS, "seed": BOOTSTRAP_SEED},
        "thresholds": {
            "fleiss_kappa": MIN_KAPPA,
            "overlap_goals_per_level": MIN_OVERLAP_PER_LEVEL,
            "overlap_goals_total": MIN_OVERLAP_TOTAL,
            "finite_bootstrap_share": MIN_FINITE_SHARE,
        },
        "n_goals": len(goals),
        "n_standard_harness_days": len(fr),
        "classes": classes,
        "class_goal_ids": members,
        "goal_rates": goal_rates(fr),
        "held_out_goal_ids": sorted(set(goals) - discovery_ids(members)),
        "scaffold_era_boundaries": {key: str(day) for key, day in era_rows},
        "discovery": ledger,
        "citation_audit": audit,
        "evidence_by_finding_id": evidence,
        "agreement": agreement,
        "tests": tests,
        "sensitivity": sensitivity,
        "matching_held_out_associations": supported,
        "spot_check_goal_ids": spot_ids,
        "human_validation": human_validation(root, spot_ids, majority, schema),
    }
    write_json(
        analysis / "goal_labels.json",
        {
            "labels": majority,
            "per_labeller": {g: [lab[g] for lab in labellers] for g in sorted(goals)},
        },
    )
    return result, {"fig": plot(ledger, tests)}


if __name__ == "__main__":
    root = Path.cwd()
    with duckdb.connect(str(root / CENSUS), read_only=True) as connection:
        print(json.dumps(build_packets(connection, root)))
