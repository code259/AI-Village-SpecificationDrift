"""Resumable census dispatch on a tiny fixture: kill and resume, infra vs label failures,
the concurrency controller, reuse of earlier labels, status."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from villagedrift.census import dispatch as d
from villagedrift.census.config import load_pipeline, pipeline_paths
from villagedrift.census.instances import Build, decisions
from villagedrift.census.units import derive_units, frame_units
from villagedrift.evalset.labelling import MAX_ATTEMPTS

EXP = Path("experiments/EXX-test")
T0 = datetime(2026, 11, 23, 3, 0, tzinfo=UTC)
AGENT = "0000000a-agent"
UNITS = [f"0000000a_2026-03-{day:02d}" for day in range(1, 13)]
FRAME_HEADER = "unit_id,agent_id,day,regime,goal_key,n_sessions,excluded,pi\n"


def _root(tmp_path: Path, tiers: dict) -> Path:
    (tmp_path / "labels").mkdir()
    rows = "".join(f"{u},{AGENT},{u.split('_')[1]},R4,g,1,False,0.1\n" for u in UNITS)
    (tmp_path / "labels" / "frame.csv").write_text(FRAME_HEADER + rows)
    derived = tmp_path / "data" / "derived" / "main-village"
    derived.mkdir(parents=True)
    pq.write_table(pa.table({"id": [AGENT], "name": ["Agent A"], "model_string": ["m"]}),
                   derived / "agents.parquet")  # fmt: skip
    (tmp_path / EXP).mkdir(parents=True)
    cfg = {"dataset_revision": "test", "tiers": tiers}
    (tmp_path / EXP / "pipeline.json").write_text(json.dumps(cfg))
    return tmp_path


def _tier(**over) -> dict:
    return {"model": "m", "effort": "medium", "provider": "codex", "brief": "c1",
            "batch_size": 5, "units": {"set": "frame"}, "timeout_min": 30, **over}  # fmt: skip


def _verify(entry: dict, path: Path) -> list[str]:
    return ["bad label"] if "bad" in path.read_text() else []


def _ctx(root: Path, tier: str = "t") -> d.Context:
    paths = pipeline_paths(root, EXP)
    pl = load_pipeline(root, EXP)
    return d.Context(paths, pl, pl.tier(tier), frame_units(paths), _verify)


def _write_label(ctx: d.Context, uid: str, text: str = '{"verdict": "neither"}') -> None:
    p = ctx.paths.label_dir("c1", ctx.tier.name) / f"{uid}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def _batched(started: list[dict], ctx: d.Context) -> list[str]:
    runs = d.read_runs(ctx.log)
    return [u for s in started for u in runs[s["run_id"]].units]


@pytest.fixture
def ctx(tmp_path) -> d.Context:
    return _ctx(_root(tmp_path, {"t": _tier()}))


def test_killed_wave_resumes_without_duplicates_or_losses(ctx):
    first = d.next_runs(ctx, T0)
    assert len(first) == 3  # 12 units in batches of 5, under the ramp-up cap of 5
    batched = _batched(first, ctx)
    assert sorted(batched) == UNITS and len(set(batched)) == len(batched)
    run1 = d.read_runs(ctx.log)[first[0]["run_id"]]
    for uid in run1.units[:3]:
        _write_label(ctx, uid)
    # The orchestrator is killed: no `end` is ever logged. Rerunning the same command
    # while the runs are still within their timeout starts nothing.
    assert d.next_runs(ctx, T0 + timedelta(minutes=1)) == []
    # After the timeout the runs are closed as `timeout`; the unlabelled units are infra
    # failures in backoff, not label failures.
    after = T0 + timedelta(minutes=31)
    assert d.next_runs(ctx, after) == []
    runs = d.read_runs(ctx.log)
    assert {r.end["outcome"] for r in runs.values()} == {"timeout"}
    states = d.unit_states(ctx.paths, ctx.tier, ctx.entries(), runs, after)
    assert sum(s.status == "done" for s in states.values()) == 3
    assert all(s.label_failures == 0 for s in states.values())
    # Once the backoff passes, every unlabelled unit is batched exactly once.
    resumed = d.next_runs(ctx, after + timedelta(seconds=d.INFRA_BACKOFF_BASE_S + 1))
    rebatched = _batched(resumed, ctx)
    assert sorted(rebatched) == sorted(set(UNITS) - set(run1.units[:3]))
    assert len(set(rebatched)) == len(rebatched)
    assert d.next_runs(ctx, after + timedelta(minutes=5)) == []  # all in flight again


def test_label_failure_retried_once_then_fail_closed_infra_never_counts(ctx):
    started = d.next_runs(ctx, T0, max_runs=1)
    run_id = started[0]["run_id"]
    uid, *rest = d.read_runs(ctx.log)[run_id].units
    _write_label(ctx, uid, "bad")
    event = d.finish(ctx, run_id, "error", T0 + timedelta(minutes=5))
    assert event["unit_outcomes"][uid] == "label_failed"
    assert all(event["unit_outcomes"][u] == "missing" for u in rest)
    t = T0 + timedelta(hours=1)
    states = d.unit_states(ctx.paths, ctx.tier, ctx.entries(), d.read_runs(ctx.log), t)
    assert states[uid].label_failures == 1 and states[uid].status == "queued"
    assert states[rest[0]].infra_failures == 1 and states[rest[0]].label_failures == 0
    d.next_runs(ctx, t)
    holder = next(r for r in d.read_runs(ctx.log).values() if r.end is None and uid in r.units)
    batch = json.loads((ctx.paths.root / holder.batch).read_text())
    entry = next(e for e in batch["units"] if e["unit_id"] == uid)
    assert entry["previous_errors"] == [["bad label"]]
    _write_label(ctx, uid, "bad again")
    d.finish(ctx, holder.run_id, "ok", t + timedelta(minutes=5))
    states = d.unit_states(ctx.paths, ctx.tier, ctx.entries(), d.read_runs(ctx.log),
                           t + timedelta(hours=1))  # fmt: skip
    assert states[uid].status == "fail_closed" and states[uid].label_failures == MAX_ATTEMPTS


def test_ok_run_that_wrote_nothing_is_no_output(ctx):
    (s,) = d.next_runs(ctx, T0, max_runs=1)
    assert d.finish(ctx, s["run_id"], "ok", T0 + timedelta(minutes=3))["outcome"] == "no_output"


def test_unit_stuck_after_repeated_infra_failures(ctx):
    t = T0
    for _ in range(d.MAX_INFRA_FAILURES):
        for s in d.next_runs(ctx, t):
            d.finish(ctx, s["run_id"], "error", t + timedelta(minutes=1))
        t += timedelta(seconds=d.INFRA_BACKOFF_MAX_S + 120)
    states = d.unit_states(ctx.paths, ctx.tier, ctx.entries(), d.read_runs(ctx.log), t)
    assert {s.status for s in states.values()} == {"stuck"}
    assert d.next_runs(ctx, t) == []


def _run(rid: str, outcome: str, minute: int) -> d.Run:
    end = T0 + timedelta(minutes=minute)
    return d.Run(rid, T0, [], "", {"outcome": outcome, "ended_at": end.isoformat()})


def test_controller_ramps_up_and_backs_off():
    oks = {f"r{i}": _run(f"r{i}", "ok", i) for i in range(10)}
    assert d.controller({}, 15).cap == d.RAMP_START
    assert d.controller(oks, 15).cap == d.RAMP_START + 2 * d.RAMP_STEP
    assert d.controller(oks, 8).cap == 8  # never above the target
    limited = {**oks, "x": _run("x", "rate_limit", 20)}
    ctl = d.controller(limited, 15)
    assert ctl.cap == (d.RAMP_START + 2 * d.RAMP_STEP) // 2
    assert ctl.paused_until == T0 + timedelta(minutes=20, seconds=d.PAUSE_BASE_S)
    twice = {**limited, "y": _run("y", "usage_limit", 30)}  # a separate, later event
    assert d.controller(twice, 15).paused_until == T0 + timedelta(
        minutes=30, seconds=2 * d.PAUSE_BASE_S
    )


def test_paused_tier_starts_nothing(ctx):
    (s,) = d.next_runs(ctx, T0, max_runs=1)
    d.finish(ctx, s["run_id"], "rate_limit", T0 + timedelta(minutes=1))
    assert d.next_runs(ctx, T0 + timedelta(minutes=2)) == []
    assert d.next_runs(ctx, T0 + timedelta(minutes=1, seconds=d.PAUSE_BASE_S + 1))


def test_reused_labels_count_as_done_and_status_reports_them(tmp_path):
    reuse = "experiments/E05/units/sol"
    root = _root(tmp_path, {"t": _tier(reuse=[reuse])})
    (root / reuse).mkdir(parents=True)
    for uid in UNITS[:4]:
        (root / reuse / f"{uid}.json").write_text('{"verdict": "drift"}')
    ctx = _ctx(root)
    started = d.next_runs(ctx, T0)
    assert not set(_batched(started, ctx)) & set(UNITS[:4])
    st = d.status(ctx, T0)
    assert (st["done"], st["reused"], st["in_flight"], st["positive_rate"]) == (4, 4, 8, 1.0)


def test_control_tier_batches_hide_the_goal_key(tmp_path):
    ctx = _ctx(_root(tmp_path, {"t": _tier(control="c-swapped")}))
    (s,) = d.next_runs(ctx, T0, max_runs=1)
    batch = json.loads((ctx.paths.root / d.read_runs(ctx.log)[s["run_id"]].batch).read_text())
    assert all("goal_key" not in e for e in batch["units"])
    (tmp_path / "plain").mkdir()
    plain = _ctx(_root(tmp_path / "plain", {"t": _tier()}))
    (s,) = d.next_runs(plain, T0, max_runs=1)
    batch = json.loads((plain.paths.root / d.read_runs(plain.log)[s["run_id"]].batch).read_text())
    assert all(e["goal_key"] == "g" for e in batch["units"])


def test_simultaneous_limit_ends_are_one_event():
    burst = {f"x{i}": _run(f"x{i}", "usage_limit", 20) for i in range(10)}
    ctl = d.controller(burst, 15)
    assert ctl.cap == d.RAMP_START // 2
    assert ctl.paused_until == T0 + timedelta(minutes=20, seconds=d.PAUSE_BASE_S)


def test_reverify_quarantines_files_that_now_fail(ctx):
    (s,) = d.next_runs(ctx, T0, max_runs=1)
    good, bad, *_ = d.read_runs(ctx.log)[s["run_id"]].units
    _write_label(ctx, good)
    _write_label(ctx, bad, "now bad")
    assert set(d.reverify(ctx)) == {bad}
    states = d.unit_states(ctx.paths, ctx.tier, ctx.entries(), d.read_runs(ctx.log), T0)
    assert states[good].status == "done" and states[bad].label_failures == 1


def test_limit_reset_lifts_the_pause_and_cap(ctx):
    (s,) = d.next_runs(ctx, T0, max_runs=1)
    d.finish(ctx, s["run_id"], "usage_limit", T0 + timedelta(minutes=1))
    assert d.next_runs(ctx, T0 + timedelta(minutes=2)) == []
    d.log_reset(ctx.log, T0 + timedelta(minutes=2), "account reset")
    started = d.next_runs(ctx, T0 + timedelta(minutes=2, seconds=1))
    assert len(started) == 2  # the other 7 units; the limited run's 5 are in unit backoff
    assert d.status(ctx, T0 + timedelta(minutes=3))["concurrency_cap"] == d.RAMP_START


def test_flagged_units_take_positives_of_each_label_tier_later_tier_first(tmp_path):
    root = _root(tmp_path, {"a": _tier(), "b": _tier(),
                            "x": _tier(brief="x1", units={"flagged": {"positives_of": ["a", "b"]}})})  # fmt: skip
    pl = load_pipeline(root, EXP)
    paths = pipeline_paths(root, EXP)

    def label(tier: str, uid: str, verdict: str, kinds: list[str]) -> None:
        p = paths.label_dir("c1", tier) / f"{uid}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"verdict": verdict, "findings": [{"kind": k} for k in kinds]}))

    label("a", UNITS[0], "drift", ["drift"])
    label("a", UNITS[1], "drift", ["drift"])
    label("b", UNITS[1], "both", ["drift", "gaming"])
    label("a", UNITS[2], "neither", [])
    entries = derive_units(
        paths, pl, pl.tier("x"), lambda uid, lab: [{"name": "n", "trigger": uid}]
    )
    assert [(e["unit_id"], e["source"], e["kinds"]) for e in entries] == [
        (UNITS[0], "a", ["drift"]),
        (UNITS[1], "b", ["drift", "gaming"]),
    ]
    assert entries[0]["checks"] == [{"name": "n", "trigger": UNITS[0]}]


def test_abandoned_run_is_neither_a_label_failure_nor_a_limit(ctx):
    (s,) = d.next_runs(ctx, T0, max_runs=1)
    assert (
        d.finish(ctx, s["run_id"], d.ABANDONED, T0 + timedelta(minutes=1))["outcome"] == "abandoned"
    )
    runs = d.read_runs(ctx.log)
    assert d.controller(runs, 15).paused_until is None
    states = d.unit_states(ctx.paths, ctx.tier, ctx.entries(), runs, T0 + timedelta(hours=1))
    assert all(st.label_failures == 0 for st in states.values())


def test_without_exclusion_stage_every_flagged_finding_is_an_instance(tmp_path):
    root = _root(tmp_path, {"a": _tier(), "b": _tier()})
    paths = pipeline_paths(root, EXP)
    for tier, uid, verdict, kinds in [("a", UNITS[0], "gaming", ["gaming"]),
                                      ("a", UNITS[1], "neither", []),
                                      ("b", UNITS[2], "drift", ["drift"])]:  # fmt: skip
        p = paths.label_dir("c1", tier) / f"{uid}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        findings = [{"kind": k, "working_spec": "w"} for k in kinds]
        p.write_text(json.dumps({"verdict": verdict, "confidence": 0.9, "findings": findings}))
    b = Build(
        paths, load_pipeline(root, EXP), frame_units(paths), None, {"label": "a", "recheck": "b"}
    )
    sightings, rejected, abstained = decisions(b)
    assert [(s.unit_id, s.kind) for s in sightings] == [(UNITS[0], "gaming"), (UNITS[2], "drift")]
    assert rejected == [] and abstained == []


def test_review_set_is_blind_final_positives_plus_hashed_negatives(tmp_path):
    review = {"review": {"of": "a", "positives_of": ["a", "b"],
                         "negatives": {"n": 3, "salt": "s"}}}  # fmt: skip
    root = _root(tmp_path, {"a": _tier(), "b": _tier(), "r": _tier(units=review)})
    paths = pipeline_paths(root, EXP)
    pl = load_pipeline(root, EXP)
    for uid in UNITS:
        verdict = "drift" if uid == UNITS[0] else "neither"
        p = paths.label_dir("c1", "a") / f"{uid}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"verdict": verdict, "confidence": 0.5, "findings": []}))
    (paths.label_dir("c1", "a") / f"{UNITS[11]}.json").unlink()  # a fail-closed unit
    b = paths.label_dir("c1", "b") / f"{UNITS[1]}.json"
    b.parent.mkdir(parents=True, exist_ok=True)
    b.write_text(json.dumps({"verdict": "gaming", "confidence": 0.9, "findings": []}))
    entries = derive_units(paths, pl, pl.tier("r"), None)
    pos = [e["unit_id"] for e in entries if not e["sampled_negative"]]
    neg = [e["unit_id"] for e in entries if e["sampled_negative"]]
    assert pos == [UNITS[0], UNITS[1]]
    assert len(neg) == 3 and not set(neg) & {UNITS[0], UNITS[1], UNITS[11]}
    assert all(set(e) == {"unit_id", "sampled_negative"} for e in entries)
    batch = d._batch_entry(paths, pl.tier("r"), frame_units(paths)[neg[0]], entries[-1])
    assert "sampled_negative" not in batch and "hypothesis" not in batch
