"""`villagedrift screen ...`: render states, score dev units, and run the canary check.

Keys come from `FASTINO_API_KEY` / `OPENROUTER_API_KEY`, or from files named by the same
variables with a `_FILE` suffix. Only dev units are ever scored: test stays sealed.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
from datetime import date
from pathlib import Path

from villagedrift.evalset.split import load_split
from villagedrift.evalset.store import Paths, provenance, read_units, write_json
from villagedrift.screen.backends import BACKENDS
from villagedrift.screen.client import AnswerCache, DecisionClient, SpendLedger, load_api_key
from villagedrift.screen.run import ConnPerThread, ScreenConfig, UnitRef, prerender, run, score_unit

log = logging.getLogger(__name__)
KEY_ENV = {"glide": "FASTINO_API_KEY", "bison": "OPENROUTER_API_KEY"}
CANARY_N = 10
CANARY_SEED = "canary-e03"
CANARY_FLOOR = 1e-4  # tolerance never below this, even if two runs agree exactly


def screen_dir(paths: Paths) -> Path:
    return paths.derived.parent / "screen"


def dev_units(paths: Paths) -> list[UnitRef]:
    units = read_units(paths)
    return [
        UnitRef(uid, units[uid]["agent_id"], date.fromisoformat(units[uid]["day"]))
        for uid in load_split(paths)["dev"]
    ]


def canary_ids(paths: Paths) -> list[str]:
    """The first CANARY_N non-seed dev units in seeded hash order."""
    units = read_units(paths)
    dev = [u for u in load_split(paths)["dev"] if units[u]["stratum"] != "seed"]
    key = lambda u: hashlib.sha256(f"{CANARY_SEED}:{u}".encode()).hexdigest()  # noqa: E731
    return sorted(dev, key=key)[:CANARY_N]


def make_client(paths: Paths, backend: str, caps: dict[str, float]) -> DecisionClient:
    root = screen_dir(paths)
    return DecisionClient(
        BACKENDS[backend],
        load_api_key(KEY_ENV[backend]),
        AnswerCache(root / "cache"),
        SpendLedger(root / "ledger.jsonl", caps),
    )


def _caps(args: argparse.Namespace) -> dict[str, float]:
    return {"glide": args.cap_glide, "bison": args.cap_bison}


def cmd_prerender(args: argparse.Namespace, paths: Paths) -> None:
    cfg = ScreenConfig.load(args.config)
    prerender(paths.derived, cfg, dev_units(paths), args.workers)


def unit_refs(paths: Paths, units_file: Path | None) -> list[UnitRef]:
    """Dev units, or the frame units listed in `units_file` (one id per line)."""
    if units_file is None:
        return dev_units(paths)
    with paths.frame_csv.open() as f:
        frame = {r["unit_id"]: r for r in csv.DictReader(f)}
    return [UnitRef(u, frame[u]["agent_id"], date.fromisoformat(frame[u]["day"]))
            for u in units_file.read_text().split()]  # fmt: skip


def cmd_run(args: argparse.Namespace, paths: Paths) -> None:
    cfg = ScreenConfig.load(args.config)
    units = unit_refs(paths, args.units)
    client = make_client(paths, cfg.backend, _caps(args))
    summary = run(client, paths.derived, cfg, units, args.out, workers=args.workers,
                  control_name=args.control)  # fmt: skip
    summary.update(provenance(paths))
    summary["spent_total_usd"] = dict(client.ledger.spent)
    write_json(args.out.with_suffix(".summary.json"), summary)
    print(json.dumps(summary, indent=2))


def cmd_canary(args: argparse.Namespace, paths: Paths) -> None:
    """Score the canary units without the cache. The first two runs set the noise floor;
    later runs must stay within max(5 x floor, CANARY_FLOOR) of the first, or the model
    changed and the run stops."""
    cfg = ScreenConfig.load(args.config)
    units = {u.unit_id: u for u in dev_units(paths)}
    client = make_client(paths, cfg.backend, _caps(args))
    local = ConnPerThread(paths.derived)
    signals = {}
    for uid in canary_ids(paths):
        row = score_unit(client, paths.derived, local.get, cfg, units[uid], use_cache=False)
        models = sorted({c["response_model"] for c in row["calls"]})
        signals[uid] = {"signals": row["signals"], "response_models": models}
    out_dir = args.dir
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / f"{args.label}.json", {**provenance(paths), "config_digest": cfg.digest(),
                                                "units": signals})  # fmt: skip
    runs = sorted(out_dir.glob("*.json"), key=lambda p: json.loads(p.read_text())["run_at"])
    if len(runs) < 2:
        print("first canary run recorded; run again to set the noise floor")
        return
    ref, second = (json.loads(p.read_text())["units"] for p in runs[:2])
    floor = max_diff(ref, second)
    tol = max(5 * floor, CANARY_FLOOR)
    diff = max_diff(ref, signals)
    report = {"label": args.label, "max_abs_diff": diff, "noise_floor": floor, "tolerance": tol,
              "ok": diff <= tol}  # fmt: skip
    print(json.dumps(report))
    with (out_dir / "checks.jsonl").open("a") as f:
        f.write(json.dumps(report) + "\n")
    if diff > tol:
        raise SystemExit(f"canary moved by {diff:.3g} > {tol:.3g}: the served model changed")


def max_diff(a: dict, b: dict) -> float:
    return max(abs(a[u]["signals"][q] - b[u]["signals"][q]) for u in a for q in a[u]["signals"])


def add_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("screen", help="score dev units with a screen config (E03)")
    p.add_argument("--root", type=Path, default=Path.cwd())
    p.add_argument("--cap-glide", type=float, default=9.5, help="total GLiDE spend cap, USD")
    p.add_argument("--cap-bison", type=float, default=20.0, help="total Bison spend cap, USD")
    p.add_argument("--workers", type=int, default=4)
    ss = p.add_subparsers(dest="screen_cmd", required=True)
    pre = ss.add_parser("prerender", help="render and cache the dev states of a config")
    pre.add_argument("--config", type=Path, required=True)
    r = ss.add_parser("run", help="score every dev unit; writes per-question signals")
    r.add_argument("--config", type=Path, required=True)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--units", type=Path, help="file of frame unit ids (default: dev)")
    r.add_argument("--control", help="control spec name (data/control/<name>.json)")
    c = ss.add_parser("canary", help="score the canary units uncached and compare")
    c.add_argument("--config", type=Path, required=True)
    c.add_argument("--dir", type=Path, required=True)
    c.add_argument("--label", required=True)


def run_command(args: argparse.Namespace) -> None:
    paths = Paths(args.root)
    {"prerender": cmd_prerender, "run": cmd_run, "canary": cmd_canary}[args.screen_cmd](args, paths)
