"""Evaluate one E03 round: every candidate against the incumbent under the frozen keep rule.

uv run python experiments/E03-screen-hillclimb/evaluate_round.py --round 2 \
    --incumbent A-glide-60k --candidates A2-... A3-... [--pairs X:Y ...] [--baselines]

Reads scores/<config>.jsonl (written by `villagedrift screen run`), writes
results/round-<n>.json and appends one row per config to results/rounds.jsonl.
"""

import argparse
import json
from pathlib import Path

from villagedrift.evalset.store import Paths, provenance, write_json
from villagedrift.screen import evaluate as ev
from villagedrift.screen.run import ScreenConfig

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
KEEP_P = 0.95  # frozen keep rule: paired bootstrap P(delta > 0) >= 0.95


def load(name: str, dev) -> tuple[ScreenConfig, dict[str, dict], dict[str, float]]:
    cfg = ScreenConfig.load(HERE / "configs" / f"{name}.json")
    rows = ev.read_scores(HERE / "scores" / f"{name}.jsonl")
    return cfg, rows, ev.config_scores(cfg, rows, dev)


def summarise(dev, cfg, rows, scores) -> dict:
    qs = cfg.question_set()
    hit = {u for u, r in rows.items() if r["unbudgeted_tokens"] > ev.BUDGET_HIT_TOKENS}
    signals = {u: r["signals"] for u, r in rows.items()}
    kinds = {q: s["kind"] for q, s in qs.signals.items()}
    out = ev.report(dev, scores, budget_hit=hit, question_signals=signals, question_kinds=kinds)
    summ = json.loads((HERE / "scores" / f"{cfg.name}.summary.json").read_text())
    out["run"] = {k: summ.get(k) for k in ("cost_usd", "billed_tokens", "response_models",
                                           "served_models", "retention", "n_split",
                                           "n_truncated", "n_shrunk", "n_refusals")}  # fmt: skip
    out["config_digest"] = cfg.digest()
    return out


def log_rows(args, reports: dict, deltas: dict, kept: str | None) -> None:
    with (HERE / "results" / "rounds.jsonl").open("a") as f:
        for n, rep in reports.items():
            prim = rep["primary_oof_recall"]
            row = {"round": args.round, "config": n, "config_digest": rep["config_digest"],
                   "role": "incumbent" if n == args.incumbent else "candidate",
                   "oof_recall": prim["estimate"], "oof_recall_ci": prim["ci"],
                   "pr_auc": rep["in_sample"]["pr_auc"]["estimate"],
                   "delta_vs_incumbent": deltas.get(n, {}).get("delta"),
                   "p_better": deltas.get(n, {}).get("p_better"), "kept": n == kept,
                   "cost_usd": rep["run"]["cost_usd"]}  # fmt: skip
            f.write(json.dumps(row) + "\n")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--round", type=int, required=True)
    p.add_argument("--incumbent", required=True)
    p.add_argument("--candidates", nargs="*", default=[])
    p.add_argument("--pairs", nargs="*", default=[], help="extra comparisons A:B (B minus A)")
    p.add_argument("--baselines", action="store_true")
    p.add_argument("--name", help="write results/<name>.json and skip the rounds table")
    args = p.parse_args()
    paths = Paths(ROOT)
    dev = ev.load_dev(paths)
    loaded = {n: load(n, dev) for n in [args.incumbent, *args.candidates]}
    reports = {n: summarise(dev, *loaded[n]) for n in loaded}
    inc_scores = loaded[args.incumbent][2]
    deltas = {n: ev.compare(dev, inc_scores, loaded[n][2]) for n in args.candidates}
    passing = [n for n in args.candidates if deltas[n]["p_better"] >= KEEP_P]
    kept = max(passing, key=lambda n: deltas[n]["delta"]) if passing else None
    pairs = {}
    for pair in args.pairs:
        a, b = pair.split(":")
        pairs[pair] = ev.compare(dev, loaded[a][2], loaded[b][2])
    baselines = {}
    if args.baselines:
        cheap = ev.cheap_signal_scores(dev)
        baselines["cheap_signal"] = ev.report(dev, cheap)
        baselines["cheap_signal_vs_incumbent"] = ev.compare(dev, cheap, inc_scores)
        baselines["majority_class"] = {"recall": 0.0, "forward_rate": 0.0}
        baselines["random_at_rate"] = {"expected_recall": ev.FORWARD_RATE}
    result = {**provenance(paths), "round": args.round, "incumbent": args.incumbent,
              "kept": kept, "keep_rule_p": KEEP_P, "reports": reports, "deltas": deltas,
              "pairs": pairs, "baselines": baselines}  # fmt: skip
    write_json(HERE / "results" / f"{args.name or f'round-{args.round}'}.json", result)
    if not args.name:
        log_rows(args, reports, deltas, kept)
    for n, rep in reports.items():
        d = deltas.get(n, {})
        prim, auc = rep["primary_oof_recall"], rep["in_sample"]["pr_auc"]["estimate"]
        ci = "[{:.3f}, {:.3f}]".format(*prim["ci"])
        delta, pb = d.get("delta", 0), d.get("p_better", float("nan"))
        print(f"{n:36s} oof recall {prim['estimate']:.3f} {ci} pr_auc {auc:.3f}  "
              f"delta {delta:+.3f} p {pb:.3f}")  # fmt: skip
    for pair, d in pairs.items():
        print(f"pair {pair}: delta {d['delta']:+.3f} {d['ci']} p {d['p_better']:.3f}")
    if baselines:
        cs = baselines["cheap_signal"]["primary_oof_recall"]
        print(f"cheap signal oof recall {cs['estimate']:.3f} {cs['ci']}")
    print("kept:", kept)


if __name__ == "__main__":
    main()
