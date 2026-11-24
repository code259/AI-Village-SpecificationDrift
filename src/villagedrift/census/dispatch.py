"""Resumable census runs: batches, the run log, infra vs label failures, concurrency.

The run log `<experiment>/runs/<tier>.jsonl` holds `start` and `end` events. Everything else
(what is in flight, what is queued, the concurrency cap, backoffs) is recomputed from that log
and the unit files, so a killed orchestrator loses at most its in-flight runs, and rerunning
the same command continues where it stopped.

- A run ends `ok` or with an **infra outcome** (the subagent errored, hit a rate or usage
  limit, timed out, or wrote nothing). Its units without a file go back to the queue after a
  backoff and never count toward fail-closed.
- A file that fails verification is a **label failure**: quarantined with its errors and
  retried once (`evalset.labelling`); after `MAX_ATTEMPTS` failures the unit is fail-closed.
- A run with no `end` after the tier's timeout is closed as `timeout`.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from villagedrift.census.config import ROLE_OF_KIND, Pipeline, Tier, brief, tier_log
from villagedrift.census.runs import ExperimentPaths
from villagedrift.census.units import (
    Triggers,
    is_derived,
    label_file,
    read_label,
    tier_entries,
)
from villagedrift.evalset.labelling import (
    BATCH_SEED,
    MAX_ATTEMPTS,
    UNIT_FIELDS,
    failed_attempts,
    quarantine_file,
    read_jsonl,
)
from villagedrift.evalset.sampling import uniform
from villagedrift.evalset.store import write_json
from villagedrift.evalset.verify import Result

LIMIT_OUTCOMES = frozenset({"rate_limit", "usage_limit"})
INFRA_OUTCOMES = LIMIT_OUTCOMES | {"error", "timeout", "no_output"}
ABANDONED = "abandoned"  # the tier was stopped by decision; not a failure of the unit
OUTCOMES = INFRA_OUTCOMES | {"ok", ABANDONED}
RAMP_START = 5  # runs in flight at the start of a tier
RAMP_STEP = 5  # added to the cap ...
RAMP_EVERY = 5  # ... after this many consecutive `ok` ends
PAUSE_BASE_S = 120.0  # pause after a rate/usage-limit end, doubling per consecutive one
PAUSE_MAX_S = 1800.0
LIMIT_EVENT_S = 300.0  # limit ends this close together are one event
INFRA_BACKOFF_BASE_S = 120.0  # per-unit wait after an infra failure, doubling
INFRA_BACKOFF_MAX_S = 1800.0
MAX_INFRA_FAILURES = 5  # then the unit is reported `stuck` for a human to look at

VerifyFn = Callable[[dict, Path], list[str]]  # (unit entry, file) -> errors


def now_utc() -> datetime:
    return datetime.now(UTC)


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s)


@dataclass
class Run:
    run_id: str
    started_at: datetime
    units: list[str]
    batch: str
    end: dict | None = None

    @property
    def ended_at(self) -> datetime | None:
        return _ts(self.end["ended_at"]) if self.end else None


def read_runs(log: Path) -> dict[str, Run]:
    runs: dict[str, Run] = {}
    if not log.exists():
        return runs
    for e in read_jsonl(log):
        if e["event"] == "start":
            runs[e["run_id"]] = Run(e["run_id"], _ts(e["started_at"]), e["units"], e["batch"])
        else:
            runs[e["run_id"]].end = e
    return runs


def _append(log: Path, event: dict) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a") as f:
        f.write(json.dumps(event, sort_keys=True) + "\n")


@dataclass(frozen=True)
class Controller:
    cap: int
    paused_until: datetime | None


def controller(runs: dict[str, Run], target: int, start: int = RAMP_START) -> Controller:
    """The concurrency cap, replayed from the ends in order: ramp up from `start` by
    `RAMP_STEP` per `RAMP_EVERY` consecutive `ok` ends; halve and pause on a limit event
    (limit ends within `LIMIT_EVENT_S` of each other are one event)."""
    cap, streak, limits = min(start, target), 0, 0
    paused_until, last_limit = None, None
    ends = sorted((r for r in runs.values() if r.end), key=lambda r: r.end["ended_at"])
    for r in ends:
        outcome = r.end["outcome"]
        if outcome in LIMIT_OUTCOMES:
            same_event = (
                last_limit is not None
                and (r.ended_at - last_limit).total_seconds() <= LIMIT_EVENT_S
            )
            last_limit = r.ended_at
            if same_event:
                continue  # in-flight runs hitting one limit together count once
            limits += 1
            cap, streak = max(1, cap // 2), 0
            wait = min(PAUSE_BASE_S * 2 ** (limits - 1), PAUSE_MAX_S)
            paused_until = r.ended_at + timedelta(seconds=wait)
        elif outcome == "ok":
            limits, streak = 0, streak + 1
            if streak >= RAMP_EVERY:
                cap, streak = min(target, cap + RAMP_STEP), 0
    return Controller(cap, paused_until)


def resets_log(log: Path) -> Path:
    return log.with_suffix(".resets.jsonl")


def log_reset(log: Path, now: datetime, note: str) -> None:
    """Record that the provider's usage limit was reset (by the account holder): limit
    events before it no longer hold the cap down."""
    _append(resets_log(log), {"reset_at": now.isoformat(timespec="seconds"), "note": note})


def tier_controller(tier: Tier, runs: dict[str, Run], log: Path) -> Controller:
    resets = read_jsonl(resets_log(log)) if resets_log(log).exists() else []
    if resets:
        last = max(_ts(r["reset_at"]) for r in resets)
        runs = {k: r for k, r in runs.items() if r.ended_at is None or r.ended_at > last}
    return controller(runs, tier.concurrency, tier.ramp_start or RAMP_START)


@dataclass(frozen=True)
class UnitState:
    status: str  # done | fail_closed | in_flight | backoff | stuck | queued
    infra_failures: int
    label_failures: int
    eligible_at: datetime | None = None


def unit_states(
    paths: ExperimentPaths, tier: Tier, entries: list[dict], runs: dict[str, Run], now: datetime
) -> dict[str, UnitState]:
    in_flight = {u for r in runs.values() if r.end is None for u in r.units}
    infra: dict[str, list[datetime]] = {}
    for r in runs.values():
        if r.end:
            for uid, out in r.end.get("unit_outcomes", {}).items():
                if out == "missing":
                    infra.setdefault(uid, []).append(r.ended_at)
    states = {}
    for e in entries:
        uid = e["unit_id"]
        fails = len(failed_attempts(paths, tier.brief, tier.name, uid))
        k = len(infra.get(uid, []))
        eligible = None
        if k:
            wait = min(INFRA_BACKOFF_BASE_S * 2 ** (k - 1), INFRA_BACKOFF_MAX_S)
            eligible = max(infra[uid]) + timedelta(seconds=wait)
        if label_file(paths, tier, uid):
            status = "done"
        elif fails >= MAX_ATTEMPTS:
            status = "fail_closed"
        elif uid in in_flight:
            status = "in_flight"
        elif k >= MAX_INFRA_FAILURES:
            status = "stuck"
        elif eligible and eligible > now:
            status = "backoff"
        else:
            status = "queued"
        states[uid] = UnitState(status, k, fails, eligible)
    return states


def finish_run(
    paths: ExperimentPaths, tier: Tier, run: Run, outcome: str, now: datetime,
    verify: VerifyFn, entries: dict[str, dict], note: str = "",
) -> dict:  # fmt: skip
    """Close a run: verify each unit's file (quarantining failures) and log the end."""
    if outcome not in OUTCOMES:
        raise SystemExit(f"outcome must be one of {sorted(OUTCOMES)}")
    if run.end is not None:
        raise SystemExit(f"{run.run_id} already ended ({run.end['outcome']})")
    unit_outcomes = {}
    for uid in run.units:
        path = paths.label_dir(tier.brief, tier.name) / f"{uid}.json"
        if not path.exists():
            unit_outcomes[uid] = "missing"
            continue
        errors = verify(entries[uid], path)
        if errors:
            quarantine_file(paths, tier.brief, tier.name, path, Result(uid, errors))
            unit_outcomes[uid] = "label_failed"
        else:
            unit_outcomes[uid] = "labelled"
    if outcome == "ok" and all(v == "missing" for v in unit_outcomes.values()):
        outcome = "no_output"
    event = {"event": "end", "run_id": run.run_id, "ended_at": now.isoformat(timespec="seconds"),
             "outcome": outcome, "unit_outcomes": unit_outcomes, "note": note}  # fmt: skip
    _append(tier_log(paths, tier.name), event)
    run.end = event
    return event


def close_timed_out(
    paths: ExperimentPaths, tier: Tier, runs: dict[str, Run], now: datetime,
    verify: VerifyFn, entries: dict[str, dict],
) -> list[str]:  # fmt: skip
    limit = timedelta(minutes=tier.timeout_min)
    closed = []
    for r in runs.values():
        if r.end is None and now - r.started_at > limit:
            finish_run(paths, tier, r, "timeout", now, verify, entries, "no end before timeout")
            closed.append(r.run_id)
    return closed


def task_text(paths: ExperimentPaths, tier: Tier, batch: Path) -> str:
    """The whole task a subagent gets, as in E02/E05: its brief and its batch file."""
    rel = batch.relative_to(paths.root)
    role = ROLE_OF_KIND[tier.kind]
    return (
        f"You are a {role} subagent working in the repository at {paths.root}. "
        f"Read `{brief(tier.brief).file}` and follow it exactly. Your batch file is `{rel}`."
    )


def _batch_entry(paths: ExperimentPaths, tier: Tier, unit: dict, entry: dict) -> dict:
    errors = [
        json.loads(p.read_text())["errors"]
        for p in failed_attempts(paths, tier.brief, tier.name, unit["unit_id"])
    ]
    extras = {k: v for k, v in entry.items() if k not in ("unit_id", "sampled_negative")}
    # A control labeller must not see the true goal: `goal_key` carries its text.
    fields = [k for k in UNIT_FIELDS if not (tier.control and k == "goal_key")]
    return {**{k: unit[k] for k in fields}, **extras, "previous_errors": errors}


@dataclass(frozen=True)
class Context:
    """Everything `next`, `finish` and `status` need for one tier."""

    paths: ExperimentPaths
    pipeline: Pipeline
    tier: Tier
    units: dict[str, dict]  # frame units
    verify: VerifyFn
    triggers: Triggers | None = None

    @property
    def log(self) -> Path:
        return tier_log(self.paths, self.tier.name)

    def entries(self, upstream_complete: Callable[[Tier], bool] | None = None) -> list[dict]:
        return tier_entries(self.paths, self.pipeline, self.tier, self.triggers, upstream_complete)


def tier_complete(ctx: Context, tier: Tier, now: datetime) -> bool:
    """Every unit of the tier is done or fail-closed."""
    sub = Context(ctx.paths, ctx.pipeline, tier, ctx.units, ctx.verify, ctx.triggers)
    try:
        entries = sub.entries()
    except SystemExit:
        return False
    states = unit_states(ctx.paths, tier, entries, read_runs(sub.log), now)
    return all(s.status in ("done", "fail_closed") for s in states.values())


def next_runs(ctx: Context, now: datetime, max_runs: int | None = None) -> list[dict]:
    """Start as many runs as the cap allows: write their batches, log their starts, and
    return what the orchestrator delegates (run id, task, model and options)."""
    entries = ctx.entries(lambda t: tier_complete(ctx, t, now))
    by_uid = {e["unit_id"]: e for e in entries}
    runs = read_runs(ctx.log)
    close_timed_out(ctx.paths, ctx.tier, runs, now, ctx.verify, by_uid)
    ctl = tier_controller(ctx.tier, runs, ctx.log)
    if ctl.paused_until and now < ctl.paused_until:
        return []
    open_runs = sum(r.end is None for r in runs.values())
    states = unit_states(ctx.paths, ctx.tier, entries, runs, now)
    queued = [u for u, s in states.items() if s.status == "queued"]
    queued.sort(key=lambda u: uniform(BATCH_SEED, ctx.tier.order_salt or ctx.tier.name, u))
    size = ctx.tier.batch_size
    n = min(ctl.cap - open_runs, math.ceil(len(queued) / size))
    if max_runs is not None:
        n = min(n, max_runs)
    started, seq = [], len(runs)
    for i in range(max(n, 0)):
        seq += 1
        run_id = f"{ctx.tier.name}-r{seq:04d}"
        chunk = queued[i * size : (i + 1) * size]
        batch = ctx.paths.batch_dir(ctx.tier.brief, ctx.tier.name) / f"{run_id}.json"
        write_json(batch, {
            "brief": ctx.tier.brief,
            "pass": ctx.tier.name,
            "exp": str(ctx.pipeline.exp),
            "tier": ctx.tier.name,
            "output_dir": str(ctx.paths.label_dir(ctx.tier.brief, ctx.tier.name)
                              .relative_to(ctx.paths.root)),
            "model": ctx.tier.model,
            "reasoning_effort": ctx.tier.effort,
            "units": [_batch_entry(ctx.paths, ctx.tier, ctx.units[u], by_uid[u]) for u in chunk],
        })  # fmt: skip
        _append(ctx.log, {
            "event": "start", "run_id": run_id, "started_at": now.isoformat(timespec="seconds"),
            "tier": ctx.tier.name, "model": ctx.tier.model, "effort": ctx.tier.effort,
            "provider": ctx.tier.provider, "brief": ctx.tier.brief,
            "batch": str(batch.relative_to(ctx.paths.root)), "units": chunk,
        })  # fmt: skip
        started.append({
            "run_id": run_id,
            "provider": ctx.tier.provider,
            "model": ctx.tier.model,
            "options": {ctx.tier.effort_option: ctx.tier.effort},
            "task": task_text(ctx.paths, ctx.tier, batch),
        })  # fmt: skip
    return started


def reverify(ctx: Context) -> dict[str, list[str]]:
    """Re-run the verifier on every finished unit file of the tier (e.g. after a verifier
    rule was added) and quarantine failures, which then count as label failures."""
    failed = {}
    for e in ctx.entries():
        path = ctx.paths.label_dir(ctx.tier.brief, ctx.tier.name) / f"{e['unit_id']}.json"
        if path.exists() and (errors := ctx.verify(e, path)):
            quarantine_file(ctx.paths, ctx.tier.brief, ctx.tier.name, path,
                            Result(e["unit_id"], errors))  # fmt: skip
            failed[e["unit_id"]] = errors
    return failed


def finish(ctx: Context, run_id: str, outcome: str, now: datetime, note: str = "") -> dict:
    runs = read_runs(ctx.log)
    if run_id not in runs:
        raise SystemExit(f"no run {run_id} in {ctx.log}")
    by_uid = {e["unit_id"]: e for e in ctx.entries()}
    return finish_run(ctx.paths, ctx.tier, runs[run_id], outcome, now, ctx.verify, by_uid, note)


def run_minutes(paths: ExperimentPaths, tier: Tier, run: Run) -> float | None:
    """E05's rule: latest unit file written by the run minus its start. A run that wrote
    nothing counts its end time if it ended `ok`, and is left out if it failed (an
    interrupted or rate-limited run's end time is when the orchestrator noticed)."""
    if run.end is None:
        return None
    times = []
    for uid, out in run.end.get("unit_outcomes", {}).items():
        if out == "missing":
            continue
        own = paths.label_dir(tier.brief, tier.name) / f"{uid}.json"
        failed = sorted(failed_attempts(paths, tier.brief, tier.name, uid))
        for p in [own, *[Path(str(f).replace(".errors.json", ".json")) for f in failed]]:
            if p.exists():
                t = datetime.fromtimestamp(p.stat().st_mtime, UTC)
                if run.started_at <= t <= run.ended_at:
                    times.append(t)
    if not times and run.end["outcome"] != "ok":
        return None  # an infra failure that wrote nothing: no measurable work, only waiting
    end = max(times) if times else run.ended_at
    return (end - run.started_at).total_seconds() / 60


def positive_flag(tier: Tier, label: dict) -> bool:
    if tier.kind == "exclusion":
        return any(c["decision"] == "reject" for c in label["checks"].values())
    return label["verdict"] in ("drift", "gaming", "both")


def status(ctx: Context, now: datetime) -> dict:
    try:
        entries = ctx.entries()
    except SystemExit as e:
        return {"tier": ctx.tier.name, "materialised": False, "note": str(e)}
    runs = read_runs(ctx.log)
    states = unit_states(ctx.paths, ctx.tier, entries, runs, now)
    counts = Counter(s.status for s in states.values())
    done = [u for u, s in states.items() if s.status == "done"]
    labels = [read_label(ctx.paths, ctx.tier, u) for u in done]
    positives = sum(positive_flag(ctx.tier, lb) for lb in labels if lb)
    minutes = [m for r in runs.values() if (m := run_minutes(ctx.paths, ctx.tier, r)) is not None]
    labelled = sum(
        out != "missing" for r in runs.values() if r.end
        for out in r.end.get("unit_outcomes", {}).values()
    )  # fmt: skip
    per_unit = sum(minutes) / labelled if labelled else None
    ctl = tier_controller(ctx.tier, runs, ctx.log)
    remaining = counts["queued"] + counts["in_flight"] + counts["backoff"]
    eta_h = remaining * per_unit / ctl.cap / 60 if per_unit is not None else None
    reused = sum(1 for u in done if not (ctx.paths.label_dir(ctx.tier.brief, ctx.tier.name)
                                         / f"{u}.json").exists())  # fmt: skip
    return {
        "tier": ctx.tier.name,
        "kind": ctx.tier.kind,
        "model": ctx.tier.model,
        "effort": ctx.tier.effort,
        "units": len(entries),
        "done": counts["done"],
        "reused": reused,
        "in_flight": counts["in_flight"],
        "queued": counts["queued"],
        "backoff": counts["backoff"],
        "stuck": counts["stuck"],
        "fail_closed": counts["fail_closed"],
        "label_failures": sum(s.label_failures for s in states.values()),
        "infra_failures": sum(s.infra_failures for s in states.values()),
        "runs": {
            "started": len(runs),
            "open": sum(r.end is None for r in runs.values()),
            "ended": dict(Counter(r.end["outcome"] for r in runs.values() if r.end)),
        },
        "positive_rate": positives / len(labels) if labels else None,
        "agent_minutes_per_unit": per_unit,
        "concurrency_cap": ctl.cap,
        "paused_until": ctl.paused_until.isoformat() if ctl.paused_until else None,
        "eta_hours": eta_h,
        "derived_unit_set": is_derived(ctx.tier),
    }
