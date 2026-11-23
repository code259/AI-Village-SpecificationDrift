"""E03 figures from results/: ablation, hill-climb curve, reliability diagrams.

uv run --group figs python experiments/E03-screen-hillclimb/figures.py --final <round>
"""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS, FIGS = HERE / "results", HERE / "figs"
INK, MUTED, GRID = "#0b0b0b", "#52514e", "#e4e3df"
SERIES = ("#2a78d6", "#eb6834", "#1baf7a")  # reference categorical slots 1-3


def style(ax, title: str, ylabel: str) -> None:
    ax.set_title(title, loc="left", color=INK, fontsize=11)
    ax.set_ylabel(ylabel, color=MUTED)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.tick_params(colors=MUTED)


def ablation(r1: dict) -> None:
    names = list(r1["reports"])
    est = [r1["reports"][n]["primary_oof_recall"]["estimate"] for n in names]
    ci = [r1["reports"][n]["primary_oof_recall"]["ci"] for n in names]
    if r1.get("baselines"):
        names.append("E-cheap-signal")
        b = r1["baselines"]["cheap_signal"]["primary_oof_recall"]
        est.append(b["estimate"])
        ci.append(b["ci"])
    fig, ax = plt.subplots(figsize=(7, 3.6))
    x = range(len(names))
    err = [
        [e - c[0] for e, c in zip(est, ci, strict=True)],
        [c[1] - e for e, c in zip(est, ci, strict=True)],
    ]
    ax.bar(x, est, width=0.55, color=SERIES[0])
    ax.errorbar(x, est, yerr=err, fmt="none", ecolor=INK, capsize=3, linewidth=1)
    ax.axhline(0.60, color=MUTED, linestyle="--", linewidth=1)
    ax.text(len(names) - 0.5, 0.61, "random at 0.60", color=MUTED, ha="right", fontsize=8)
    ax.set_xticks(list(x), names, rotation=15, fontsize=8)
    ax.set_ylim(0, 1)
    style(ax, "Round 1: out-of-fold recall at forwarding rate 0.60 (95% CI)", "weighted recall")
    fig.tight_layout()
    fig.savefig(FIGS / "ablation.png", dpi=150)


def hillclimb() -> None:
    rows = [json.loads(x) for x in (RESULTS / "rounds.jsonl").read_text().splitlines()]
    rounds = sorted({r["round"] for r in rows})
    inc = [next(r for r in rows if r["round"] == k and r["role"] == "incumbent") for k in rounds]
    fig, ax = plt.subplots(figsize=(7, 3.6))
    cand = [r for r in rows if r["role"] == "candidate"]
    ax.scatter([r["round"] for r in cand], [r["oof_recall"] for r in cand], s=28,
               color=SERIES[1], label="candidate", zorder=3)  # fmt: skip
    lo = [r["oof_recall_ci"][0] for r in inc]
    hi = [r["oof_recall_ci"][1] for r in inc]
    ax.fill_between(rounds, lo, hi, color=SERIES[0], alpha=0.15, linewidth=0)
    ax.plot(rounds, [r["oof_recall"] for r in inc], color=SERIES[0], linewidth=2, marker="o",
            markersize=6, label="incumbent (95% CI)")  # fmt: skip
    kept = [r for r in cand if r["kept"]]
    ax.scatter([r["round"] for r in kept], [r["oof_recall"] for r in kept], s=60, facecolors="none",
               edgecolors=INK, linewidths=1.5, label="kept", zorder=4)  # fmt: skip
    ax.set_xticks(rounds)
    ax.set_xlabel("round", color=MUTED)
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    style(ax, "Hill-climb: out-of-fold recall at forwarding rate 0.60", "weighted recall")
    fig.tight_layout()
    fig.savefig(FIGS / "hillclimb.png", dpi=150)


def reliability(rep: dict, name: str) -> None:
    panels = [("combined vs positive", rep["calibration_combined"])]
    for q in ("drift", "gaming"):
        if q in rep.get("questions", {}):
            panels.append((f"{q} question vs {q}", rep["questions"][q]["calibration"]))
    fig, axes = plt.subplots(1, len(panels), figsize=(3.2 * len(panels), 3.3), sharey=True)
    for ax, (title, cal) in zip(axes, panels, strict=True):
        bins = cal["bins"]
        ax.plot([0, 1], [0, 1], color=MUTED, linestyle="--", linewidth=1)
        ax.plot([b["mean_prob"] for b in bins], [b["observed"] for b in bins], color=SERIES[0],
                linewidth=2)  # fmt: skip
        ax.scatter([b["mean_prob"] for b in bins], [b["observed"] for b in bins],
                   s=[20 + 400 * b["share"] for b in bins], color=SERIES[0], zorder=3)  # fmt: skip
        ece, ci = cal["ece"], cal["ci"]
        style(ax, f"{title}\nECE {ece:.3f} [{ci[0]:.3f}, {ci[1]:.3f}]", "observed rate")
        ax.set_xlabel("predicted probability", color=MUTED)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
    fig.suptitle(f"Reliability, {name} (marker area = weight share)", x=0.01, ha="left",
                 fontsize=10, color=INK)  # fmt: skip
    fig.tight_layout()
    fig.savefig(FIGS / "reliability.png", dpi=150)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--final", type=int, required=True, help="round whose incumbent is final")
    args = p.parse_args()
    FIGS.mkdir(exist_ok=True)
    ablation(json.loads((RESULTS / "round-1.json").read_text()))
    hillclimb()
    final = json.loads((RESULTS / f"round-{args.final}.json").read_text())
    name = final["kept"] or final["incumbent"]
    reliability(final["reports"][name], name)


if __name__ == "__main__":
    main()
