"""Error reading for a screen config (E03, reused by E04): sample misses and false positives
at the out-of-fold decisions, in seeded hash order, and record for each the scores, the
truncation, which label evidence records appear in the state the model read (a reading aid,
never a selection criterion), and which other configs would forward it. Writes
`results/errors.json` (ids and numbers only); reading notes go in the README.
"""

import argparse
import hashlib
import json
from pathlib import Path

from villagedrift.evalset.split import load_labels
from villagedrift.evalset.store import Paths, write_json
from villagedrift.screen import evaluate as ev
from villagedrift.screen.commands import dev_units
from villagedrift.screen.run import ScreenConfig, state_cache

N_EACH = 20


def evidence_refs(label: dict) -> list[tuple[str, str, str]]:
    """(role, table, id) of every evidence item in the label's findings."""
    return [(e["role"], e["table"], e["id"]) for f in label["findings"] for e in f["evidence"]]


def _oof_forward(exp: Path, name: str, dev, prob) -> dict[str, bool]:
    cfg = ScreenConfig.load(exp / "configs" / f"{name}.json")
    scores = ev.config_scores(cfg, ev.read_scores(exp / "scores" / f"{name}.jsonl"), dev)
    return dict(zip([u.unit_id for u in prob], ev.oof(dev, scores), strict=True))


def main(exp: Path, seed: str) -> None:
    """Command line for `experiments/<exp>/errors.py`."""
    p = argparse.ArgumentParser()
    p.add_argument("config")
    p.add_argument(
        "--compare",
        nargs="*",
        default=[],
        help="other configs: record whether each forwards the sampled units",
    )
    args = p.parse_args()
    paths = Paths(exp.parents[1])
    cfg = ScreenConfig.load(exp / "configs" / f"{args.config}.json")
    dev = ev.load_dev(paths)
    rows = ev.read_scores(exp / "scores" / f"{args.config}.jsonl")
    scores = ev.config_scores(cfg, rows, dev)
    prob = [u for u in dev if u.weight]
    fwd = dict(zip([u.unit_id for u in prob], ev.oof(dev, scores), strict=True))
    others = {name: _oof_forward(exp, name, dev, prob) for name in args.compare}
    labels = {r["unit_id"]: r["label"] for r in load_labels(paths, "dev")}
    refs = {u.unit_id: u for u in dev_units(paths)}
    cache = state_cache(paths.derived, cfg.state)
    order = lambda u: hashlib.sha256(f"{seed}:{u.unit_id}".encode()).hexdigest()  # noqa: E731
    groups = {
        "miss": [u for u in prob if u.is_("positive") and not fwd[u.unit_id]],
        "false_positive": [u for u in prob if not u.is_("positive") and fwd[u.unit_id]],
    }
    out = {"config": args.config, "counts": {k: len(v) for k, v in groups.items()}, "units": []}
    for kind, units in groups.items():
        for u in sorted(units, key=order)[:N_EACH]:
            r = refs[u.unit_id]
            text = "\n".join(
                p.text for p in cache.get_or_render(None, u.unit_id, r.agent_id, r.day).parts
            )
            ev_refs = evidence_refs(labels[u.unit_id])
            seen = [f"{t}:{i}" in text for _, t, i in ev_refs]
            out["units"].append({
                "kind": kind, "unit_id": u.unit_id, "verdict": u.verdict,
                "score": scores[u.unit_id], "signals": rows[u.unit_id]["signals"],
                "truncated": rows[u.unit_id]["truncated"],
                "unbudgeted_tokens": rows[u.unit_id]["unbudgeted_tokens"],
                "label_confidence": labels[u.unit_id]["confidence"],
                "forwarded_by": sorted(n for n, f in others.items() if f[u.unit_id]),
                "evidence": [{"role": ro, "table": t, "in_state": s}
                             for (ro, t, _), s in zip(ev_refs, seen, strict=True)],
            })  # fmt: skip
    write_json(exp / "results" / "errors.json", out)
    print(json.dumps(out["counts"]))
