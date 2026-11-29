"""`villagedrift census ...`: E05 arm commands (`batches`, `start`, `verify`, `evaluate`) and
the pipeline commands over `<exp>/pipeline.json` tiers (`next`, `finish`, `status`, `pack`).
`integrity` covers both.

E05 batches only dev units. Pipeline tiers batch whatever unit set their config names; test
labels are never read by any of these commands.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from datetime import timedelta
from pathlib import Path

from villagedrift import control
from villagedrift.bundles import trajectory_bundle
from villagedrift.census import (
    calibration,
    database,
    dispatch,
    pipeline,
    report,
    runs,
)
from villagedrift.census import final_validation as fv
from villagedrift.census.config import Tier, brief, load_pipeline, pipeline_paths
from villagedrift.census.evaluate import evaluate_all
from villagedrift.census.runs import ExperimentPaths
from villagedrift.census.units import label_file
from villagedrift.clock import day_start_utc
from villagedrift.evalset.commands import _connect
from villagedrift.evalset.labelling import make_batches, verify_pass
from villagedrift.evalset.split import load_split
from villagedrift.evalset.store import provenance, write_json


def batches(paths: runs.ExperimentPaths, arm_name: str, round_name: str) -> None:
    a = runs.arm(arm_name)
    header = {"model": a.model, "reasoning_effort": a.effort}
    dev = sorted(load_split(paths)["dev"])
    for p in make_batches(paths, runs.BRIEF, a.name, a.batch_size, round_name, dev, header):
        print(p.relative_to(paths.root))


def start(paths: runs.ExperimentPaths, arm_name: str, batch: Path) -> None:
    """Log the run start and print the task text to delegate."""
    batch = batch.resolve()
    runs.log_start(paths, runs.arm(arm_name), batch)
    print(runs.task_text(paths, batch))


def verify(paths: runs.ExperimentPaths, arm_name: str, quarantine: bool) -> None:
    results = verify_pass(_connect(paths), paths, runs.BRIEF, arm_name, quarantine)
    failed = [r for r in results if not r.ok]
    for r in failed:
        extra = f" (+{len(r.errors) - 1})" if r.errors[1:] else ""
        print(f"FAIL {r.unit_id}: {r.errors[0]}{extra}")
    print(f"{arm_name}: {len(results) - len(failed)}/{len(results)} labels pass")


def integrity(paths: runs.ExperimentPaths) -> None:
    problems = runs.integrity_problems(paths)
    for p in problems:
        print(p)
    if problems:
        raise SystemExit(1)
    print("integrity OK")


def evaluate(paths: runs.ExperimentPaths, arm_names: list[str], chosen: str | None) -> None:
    decisions = evaluate_all(paths, arm_names, chosen)["decisions"]
    print(json.dumps({k: v for k, v in decisions.items() if k != "vs_best"}, indent=1))


def control_guard(root: Path, tier: Tier) -> None:
    """Control mode changes what every tool prints in this checkout, so a control tier runs
    only with its own control active, and no other tier runs while one is active."""
    active = control.load_active(root)
    if tier.control is None and active is not None:
        raise SystemExit(f"control {active.name} is active; run `census control-off` first")
    if tier.control is not None and (active is None or active.name != tier.control):
        raise SystemExit(f"{tier.name} needs control {tier.control} active (`control-on`)")


def next_cmd(root: Path, exp: Path, tier: str, max_runs: int | None) -> None:
    """Start the runs the concurrency cap allows; one JSON line per run to delegate."""
    control_guard(root, load_pipeline(root, exp).tier(tier))
    started = dispatch.next_runs(pipeline.context(root, exp, tier), dispatch.now_utc(), max_runs)
    for run in started:
        print(json.dumps(run))
    if not started:
        print(json.dumps(dispatch.status(pipeline.context(root, exp, tier), dispatch.now_utc())))


def finish_cmd(root: Path, exp: Path, tier: str, run_id: str, outcome: str, note: str) -> None:
    event = dispatch.finish(pipeline.context(root, exp, tier), run_id, outcome,
                            dispatch.now_utc(), note)  # fmt: skip
    print(json.dumps({k: event[k] for k in ("run_id", "outcome", "unit_outcomes")}))


def status_cmd(root: Path, exp: Path, tier: str | None) -> None:
    pl = load_pipeline(root, exp)
    names = [tier] if tier else list(pl.tiers)
    now = dispatch.now_utc()
    tiers = {n: dispatch.status(pipeline.context(root, exp, n), now) for n in names}
    report = {"at": now.isoformat(timespec="seconds"), "tiers": tiers}
    if tier is None:
        write_json(root / exp / "status.json", report)
    cols = ("units", "done", "reused", "in_flight", "queued", "backoff", "stuck",
            "infra_failures", "label_failures", "fail_closed")  # fmt: skip
    print(f"{'tier':24}" + "".join(f"{c[:9]:>10}" for c in cols) + "  pos.rate  min/unit  eta h")
    for n, st in report["tiers"].items():
        if not st.get("materialised", True):
            print(f"{n:24}  (unit set not materialised: upstream not complete)")
            continue
        fmt = lambda v: "-" if v is None else f"{v:.2f}"  # noqa: E731
        print(f"{n:24}" + "".join(f"{st[c]:>10}" for c in cols)
              + f"  {fmt(st['positive_rate']):>8}  {fmt(st['agent_minutes_per_unit']):>8}"
              + f"  {fmt(st['eta_hours']):>5}")  # fmt: skip


def control_build(
    root: Path, exp: Path, tier_name: str | None, name: str | None, kind: str | None,
    units_file: Path | None,
) -> None:  # fmt: skip
    """Write a control spec to data/ and its id-only record to <exp>/controls/: for a
    control tier's units, or for a named control over a file of unit ids (GLiDE controls)."""
    if tier_name is not None:
        ctx = pipeline.context(root, exp, tier_name)
        if ctx.tier.control is None:
            raise SystemExit(f"{tier_name} has no control")
        name = ctx.tier.control
        kind = next(k for k in control.CONTROL_KINDS if k in name)
        ids = [e["unit_id"] for e in ctx.entries()]
    elif name and kind and units_file:
        ids = units_file.read_text().split()
    else:
        raise SystemExit("control-build needs --tier, or --name, --kind and --units")
    paths = pipeline_paths(root, exp)
    spec = control.build_control(pipeline.connection(paths), name, kind, ids)
    write_json(control.spec_path(root, name), spec.to_json())
    write_json(paths.exp / "controls" / f"{name}.json", spec.public_record())
    print(json.dumps(spec.public_record(), indent=1))


def control_on(root: Path, exp: Path, tier_name: str) -> None:
    t = load_pipeline(root, exp).tier(tier_name)
    if t.control is None:
        raise SystemExit(f"{t.name} has no control")
    if (active := control.load_active(root)) is not None:
        raise SystemExit(f"control {active.name} is already active")
    shutil.copyfile(control.spec_path(root, t.control), control.active_path(root))
    print(f"control {t.control} active: bundle/record/query now serve the substituted spec")


def control_off(root: Path) -> None:
    control.active_path(root).unlink(missing_ok=True)
    print("control mode off")


def control_leaks(root: Path, exp: Path, tier_name: str) -> None:
    """Grep everything a control labeller reads that varies by unit (its batch files and
    the control's tool log) for the units' true goal texts; writes the result."""
    t = load_pipeline(root, exp).tier(tier_name)
    assert t.control is not None
    spec = control.load_spec(root, t.control)
    log = control.control_dir(root) / "tool_log" / f"{t.control}.log"
    text = log.read_text() if log.exists() else ""
    batches = sorted(pipeline_paths(root, exp).batch_dir(t.brief, t.name).glob("*.json"))
    batch_text = "\n".join(p.read_text() for p in batches)
    hits = control.leak_hits(spec, text + "\n" + batch_text)
    calls = sum(line.startswith(control.LOG_HEADER) for line in text.splitlines())
    result = {"control": t.control, "tool_calls_logged": calls,
              "log_chars": len(text), "batch_files": len(batches), "units": spec.units,
              "units_with_hits": sorted(hits), "n_hits": sum(len(v) for v in hits.values()),
              "true_texts_checked": sum(len(v) for v in spec.unit_texts.values())}  # fmt: skip
    write_json(root / exp / "controls" / f"{t.control}-leaks.json", result)
    print(json.dumps(result, indent=1))
    if hits:
        raise SystemExit(f"LEAK: true goal text in the tool outputs of {sorted(hits)}")


GUIDE = Path("labels") / "GUIDE.md"  # every labelling brief has the worker read it


def control_audit_cmd(root: Path, exp: Path, tier_name: str) -> None:
    """Per-worker leak audit and static-doc sensitivity of a finished control tier."""
    ctx, stages = _first_ctx(root, exp)
    t = ctx.pipeline.tier(tier_name)
    if t.control is None:
        raise SystemExit(f"{tier_name} has no control")
    static = "\n".join((root / f).read_text() for f in (brief(t.brief).file, GUIDE))
    result = report.control_audit(ctx, stages, tier_name, control.load_spec(root, t.control),
                                  static)  # fmt: skip
    write_json(root / exp / "controls" / f"{t.control}-audit.json", result)
    print(json.dumps({k: v for k, v in result.items() if k != "static_doc_units"}, indent=1,
                     default=str))  # fmt: skip


E09 = Path("experiments") / "E09-final-validation"
APPROVAL_PACKET = Path("tools") / "census-approval" / "packet.html"  # raw excerpts: gitignored
CENSUS_DB = Path("data") / "derived" / "census"


def test_eval_cmd(root: Path, exp: Path) -> None:
    """E09 A: score the sealed test split, once. Refuses if it was already scored."""
    out = root / E09 / "results" / "test.json"
    if out.exists():
        raise SystemExit(f"{out} exists: the test split is scored once")
    ctx, stages = _first_ctx(root, exp)
    result = {**provenance(ctx.paths), **fv.test_report(ctx, stages)}
    write_json(out, result)
    print(json.dumps({k: v for k, v in result.items() if k != "cant_tell_as_negative"},
                     indent=1, default=str))  # fmt: skip


def _rows(con, sql: str, params: list) -> list[dict]:
    rel = con.execute(sql, params)
    cols = [d[0] for d in rel.description]
    return [dict(zip(cols, r, strict=True)) for r in rel.fetchall()]


def approval_packet_cmd(root: Path, exp: Path) -> None:
    """E09 B: draw the frozen approval sample and write the review packet."""
    ctx, _ = _first_ctx(root, exp)
    con = pipeline.connection(ctx.paths)
    db = root / CENSUS_DB
    sample = fv.draw_approval(_rows(con, "SELECT * FROM read_parquet(?)",
                                    [str(db / "agent_days.parquet")]))  # fmt: skip
    names = dict(con.execute("SELECT id, name FROM agents").fetchall())
    sections, shas = [], []
    for k, row in enumerate(sample, 1):
        uid, day = row["unit_id"], row["day"]
        path = label_file(ctx.paths, ctx.pipeline.tier(row["final_tier"]), uid)
        assert path is not None
        shas.append(hashlib.sha256(path.read_bytes()).hexdigest())
        label = json.loads(path.read_text())
        findings = _rows(con, "SELECT * FROM read_parquet(?) WHERE unit_id = ?",
                         [str(db / "findings.parquet"), uid])  # fmt: skip
        sessions = _rows(
            con, "SELECT s.*, e.short_goal FROM read_parquet(?) s JOIN sessions_enriched e "
            "USING (session_id) WHERE s.unit_id = ? ORDER BY s.session_index",
            [str(db / "sessions.parquet"), uid])  # fmt: skip
        first = label["findings"][0] if label["findings"] else None
        key = (first["kind"], first["description"]) if first else None
        onset_sid = next(
            (f["onset_session_id"] for f in findings if (f["kind"], f["description"]) == key),
            None,
        )
        onset = con.execute(
            "SELECT session_id, day_pt, short_goal FROM sessions_enriched WHERE session_id = ?",
            [onset_sid]).fetchone() if onset_sid else None  # fmt: skip
        onset_session = dict(zip(("session_id", "day_pt", "short_goal"), onset, strict=True)
                             ) if onset else None  # fmt: skip
        bundle = trajectory_bundle(con, row["agent_id"], day_start_utc(day),
                                   day_start_utc(day + timedelta(days=1))).render()  # fmt: skip
        sections.append(fv.render_approval_item(con, k, row, label, findings, sessions,
                                                onset_session, bundle, names))  # fmt: skip
    packet_id = hashlib.sha256("".join(f"{d['unit_id']}:{h}" for d, h in zip(
        sample, shas, strict=True)).encode()).hexdigest()[:16]  # fmt: skip
    keep = ("unit_id", "agent_id", "day", "regime", "era", "group", "final_verdict",
            "final_tier", "cell_size")  # fmt: skip
    rows = [{k: str(d[k]) if k == "day" else d[k] for k in keep} for d in sample]
    write_json(
        root / E09 / "sample.json",
        {**provenance(ctx.paths), "packet_id": packet_id, "sample": rows},
    )
    packet = root / APPROVAL_PACKET
    packet.parent.mkdir(parents=True, exist_ok=True)
    packet.write_text(fv.approval_page(sections, sample, packet_id))
    print(f"packet {packet_id}: {len(sample)} items -> {packet}")


def approval_score_cmd(root: Path) -> None:
    """E09 B: score `approvals.json` against the frozen sample -> results/approval.json."""
    sample = json.loads((root / E09 / "sample.json").read_text())
    answers = json.loads((root / E09 / "approvals.json").read_text())
    if answers.get("packet_id") != sample["packet_id"]:
        raise SystemExit("approvals.json is for a different packet")
    result = {"packet_id": sample["packet_id"],
              **fv.score_approval(sample["sample"], answers["decisions"])}  # fmt: skip
    write_json(root / E09 / "results" / "approval.json", result)
    print(json.dumps(result, indent=1))


def control_reads_cmd(root: Path, exp: Path) -> None:
    """E09 C: the computed parts of the failing-control reads and the frozen read samples."""
    ctx, stages = _first_ctx(root, exp)
    final = report.final_verdicts(ctx, stages["label"], stages["recheck"])
    con = pipeline.connection(ctx.paths)
    result = {**provenance(ctx.paths), "pairs": fv.pair_reads(final, ctx.units),
              "scaffold": fv.scaffold_reads(con, final, ctx.units)}  # fmt: skip
    write_json(root / E09 / "results" / "control_reads.json", result)
    pairs = {k: v for k, v in result["pairs"].items() if k != "read_sample"}
    summary = {"pairs": pairs, "jumps": len(result["scaffold"]["dates"])}
    print(json.dumps(summary, indent=1, default=str))


def build_db(root: Path, exp: Path) -> None:
    """Rebuild the census database from the committed unit files of the frozen stages."""
    ctx, stages = _first_ctx(root, exp)
    b = database.Build(ctx.paths, ctx.pipeline, ctx.units, pipeline.connection(ctx.paths), stages)
    tables = database.build_tables(b)
    out = root / "data" / "derived" / "census"
    digests = database.write_db(tables, out)
    for name in database.TABLES:
        print(f"{name:20} {len(tables[name]):6} rows  sha256 {digests[name][:16]}")
    print(f"-> {out}")


def calibrate_cmd(root: Path, exp: Path, part: str) -> None:
    """One E06 metrics part (`census.calibration`) -> <exp>/results/<part>.json."""
    ctx, stages = _first_ctx(root, exp)
    out = calibration.run_part(ctx, part, stages)
    print(f"wrote {exp}/results/{part}.json ({len(json.dumps(out))} chars)")


def _first_ctx(root: Path, exp: Path) -> tuple[dispatch.Context, dict]:
    ctx = pipeline.context(root, exp, next(iter(load_pipeline(root, exp).tiers)))
    return ctx, json.loads((root / exp / "pipeline.json").read_text())["stages"]


def report_cmd(root: Path, exp: Path, part: str) -> None:
    """One E07 report (`census.report`) -> <exp>/results/<part>.json."""
    ctx, stages = _first_ctx(root, exp)
    out = report.run_part(ctx, part, stages)
    print(json.dumps({k: v for k, v in out.items() if k not in ("dataset_revision", "code_sha")},
                     indent=1, default=str)[:4000])  # fmt: skip


def glide_units_cmd(root: Path, exp: Path) -> None:
    ctx, _ = _first_ctx(root, exp)
    for f in report.glide_unit_files(ctx):
        print(f.relative_to(root))


def glide_leaks_cmd(root: Path, exp: Path, name: str) -> None:
    """Grep each GLiDE control state for its own unit's true goal texts."""
    paths = pipeline_paths(root, exp)
    result = report.glide_leaks(root, name, paths.derived.parent / "screen" / "states")
    write_json(paths.exp / "controls" / f"{name}-leaks.json", result)
    print(json.dumps({k: v for k, v in result.items() if k != "units_with_hits"}))
    if result["units_with_hits"]:
        raise SystemExit(f"LEAK in {name}: {result['units_with_hits'][:10]}")


def limit_reset_cmd(root: Path, exp: Path, tier: str, note: str) -> None:
    ctx = pipeline.context(root, exp, tier)
    dispatch.log_reset(ctx.log, dispatch.now_utc(), note)
    print(f"{tier}: usage-limit state reset ({note})")


def reverify_cmd(root: Path, exp: Path, tier: str) -> None:
    failed = dispatch.reverify(pipeline.context(root, exp, tier))
    for uid, errs in failed.items():
        print(f"QUARANTINED {uid}: {errs[0]}")
    print(f"{tier}: {len(failed)} files quarantined")


def pack_cmd(root: Path, exp: Path, tier: str, uid: str) -> None:
    print(pipeline.pack(pipeline.context(root, exp, tier), uid), end="")


def add_parser(sub: argparse._SubParsersAction) -> None:
    ce = sub.add_parser("census", help="census tiers (E05 arms; pipeline tiers with --exp)")
    ce.add_argument("--root", type=Path, default=Path.cwd(), help="repo root (default: cwd)")
    ce.add_argument("--exp", type=Path, help="experiment dir with pipeline.json (pipeline steps)")
    steps = ce.add_subparsers(dest="step", required=True)
    nxt = steps.add_parser("next", help="start the runs the concurrency cap allows")
    nxt.add_argument("--tier", required=True)
    nxt.add_argument("--max", dest="max_runs", type=int, help="start at most this many runs")
    fin = steps.add_parser("finish", help="verify a run's files and log its end")
    fin.add_argument("--tier", required=True)
    fin.add_argument("--run", required=True)
    fin.add_argument("--outcome", required=True, choices=sorted(dispatch.OUTCOMES))
    fin.add_argument("--note", default="")
    sta = steps.add_parser("status", help="per-tier progress; writes <exp>/status.json")
    sta.add_argument("--tier")
    cb = steps.add_parser("control-build", help="build a control spec (data/control)")
    cb.add_argument("--tier", help="a control tier (its units and control name)")
    cb.add_argument("--name", help="or: a control name, with --kind and --units")
    cb.add_argument("--kind", choices=control.CONTROL_KINDS)
    cb.add_argument("--units", type=Path, help="file of unit ids")
    for name, helptext in (
        ("control-on", "activate a control tier's spec for the tools"),
        ("control-leaks", "grep the control tool log for true goal text"),
    ):
        steps.add_parser(name, help=helptext).add_argument("--tier", required=True)
    steps.add_parser("control-off", help="deactivate control mode")
    lr = steps.add_parser("limit-reset", help="the provider's usage limit was reset")
    lr.add_argument("--tier", required=True)
    lr.add_argument("--note", default="")
    steps.add_parser("reverify", help="re-verify a tier's files; quarantine failures").add_argument(
        "--tier", required=True
    )
    steps.add_parser("control-audit", help="per-worker leak audit of a finished control tier"
                     ).add_argument("--tier", required=True)  # fmt: skip
    steps.add_parser("test-eval", help="E09 A: score the sealed test split (once)")
    steps.add_parser("approval-packet", help="E09 B: draw the approval sample, write the packet")
    steps.add_parser("approval-score", help="E09 B: score approvals.json")
    steps.add_parser("control-reads", help="E09 C: computed parts of the failing-control reads")
    steps.add_parser("build-db", help="rebuild data/derived/census from the unit files")
    cal = steps.add_parser("calibrate", help="E06 metrics for one part")
    cal.add_argument("--part", required=True, choices=calibration.PARTS)
    rep = steps.add_parser("report", help="E07 report: pilot gate, controls, funnel")
    rep.add_argument("--part", required=True, choices=sorted(report.PARTS))
    steps.add_parser("glide-units", help="write the GLiDE control unit lists (hash order)")
    gl = steps.add_parser("glide-leaks", help="grep GLiDE control states for true goal text")
    gl.add_argument("--name", required=True)
    pck = steps.add_parser("pack", help="print an exclusion-check evidence pack")
    pck.add_argument("--tier", required=True)
    pck.add_argument("--unit", required=True)
    bat = steps.add_parser("batches", help="write batch files of dev units still to label")
    bat.add_argument("--arm", required=True)
    bat.add_argument("--round", dest="round_name", required=True)
    st = steps.add_parser("start", help="log a run start and print its task text")
    st.add_argument("--arm", required=True)
    st.add_argument("--batch", type=Path, required=True)
    ver = steps.add_parser("verify", help="verify an arm's labels")
    ver.add_argument("--arm", required=True)
    ver.add_argument("--quarantine", action="store_true", help="move failing files to failed/")
    steps.add_parser("integrity", help="derived data unchanged, git changes only in outputs")
    ev = steps.add_parser("evaluate", help="E05 metrics, gate comparison, timing, decisions")
    ev.add_argument("--arms", required=True, help="comma-separated arm names")
    ev.add_argument("--chosen", help="chosen arm, for the error-reading sample")


PIPELINE_STEPS = (
    "next",
    "finish",
    "status",
    "pack",
    "control-build",
    "control-on",
    "control-off",
    "control-leaks",
    "control-audit",
    "test-eval",
    "approval-packet",
    "control-reads",
    "build-db",
    "calibrate",
    "reverify",
    "limit-reset",
    "report",
    "glide-units",
    "glide-leaks",
)


def run(args: argparse.Namespace) -> None:
    root = args.root.resolve()
    if args.step in PIPELINE_STEPS:
        if args.exp is None:
            raise SystemExit(f"census {args.step} needs --exp <experiment dir>")
        run_pipeline_step(root, args)
        return
    paths = runs.experiment_paths(root)
    if args.exp is not None:
        paths = ExperimentPaths(root, root / args.exp)
    if args.step == "batches":
        batches(paths, args.arm, args.round_name)
    elif args.step == "start":
        start(paths, args.arm, args.batch)
    elif args.step == "verify":
        verify(paths, args.arm, args.quarantine)
    elif args.step == "integrity":
        integrity(paths)
    elif args.step == "evaluate":
        evaluate(paths, args.arms.split(","), args.chosen)
    elif args.step == "approval-score":
        approval_score_cmd(root)


def run_pipeline_step(root: Path, args: argparse.Namespace) -> None:
    exp = args.exp
    if args.step == "next":
        next_cmd(root, exp, args.tier, args.max_runs)
    elif args.step == "finish":
        finish_cmd(root, exp, args.tier, args.run, args.outcome, args.note)
    elif args.step == "status":
        status_cmd(root, exp, args.tier)
    elif args.step == "pack":
        pack_cmd(root, exp, args.tier, args.unit)
    elif args.step == "control-build":
        control_build(root, exp, args.tier, args.name, args.kind, args.units)
    elif args.step == "control-on":
        control_on(root, exp, args.tier)
    elif args.step == "control-off":
        control_off(root)
    elif args.step == "control-leaks":
        control_leaks(root, exp, args.tier)
    elif args.step == "test-eval":
        test_eval_cmd(root, exp)
    elif args.step == "approval-packet":
        approval_packet_cmd(root, exp)
    elif args.step == "control-reads":
        control_reads_cmd(root, exp)
    elif args.step == "control-audit":
        control_audit_cmd(root, exp, args.tier)
    elif args.step == "build-db":
        build_db(root, exp)
    elif args.step == "calibrate":
        calibrate_cmd(root, exp, args.part)
    elif args.step == "limit-reset":
        limit_reset_cmd(root, exp, args.tier, args.note)
    elif args.step == "reverify":
        reverify_cmd(root, exp, args.tier)
    elif args.step == "report":
        report_cmd(root, exp, args.part)
    elif args.step == "glide-units":
        glide_units_cmd(root, exp)
    elif args.step == "glide-leaks":
        glide_leaks_cmd(root, exp, args.name)
