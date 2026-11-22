"""E02 power argument: expected positives and CI widths for the sampling design.

Reads only `labels/frame.csv` (every unit's inclusion probability and whether a cheap signal
fired), not the drawn units or any label. For each planning scenario (prevalence of positive
agent-days, signal lift) and each design scale it reports:
- expected non-seed positive units in the probability sample,
- the 95% half-width of a recall estimate in one split (half the positives, recall 0.8),
- the 95% half-width of the weighted prevalence estimate.
Both widths are inflated by a design effect for clustering (positives come in episodes).

Run: uv run python experiments/E02-eval-set/power.py
"""

from __future__ import annotations

import csv
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PREVALENCES = (0.02, 0.05, 0.10)
LIFTS = (1.5, 3.0)  # P(positive | signal fired) / P(positive | no signal)
SCALES = (0.5, 1.0, 2.0)  # multiply every draw's inclusion probability
SEED_UNITS, SEED_POSITIVE_RATE = 15, 0.8
CLUSTER_DEFF = 1.5  # assumed design effect from agent x goal clustering
RECALL = 0.8
Z = 1.96


def load_frame() -> list[tuple[float, bool]]:
    with (ROOT / "labels" / "frame.csv").open() as f:
        return [(float(r["pi"]), r["signal_score"] != "0") for r in csv.DictReader(f) if r["pi"]]


def unit_positive_rates(frame: list[tuple[float, bool]], prevalence: float, lift: float):
    fired = sum(s for _, s in frame) / len(frame)
    base = prevalence / (fired * lift + (1 - fired))
    return [base * lift if s else base for _, s in frame]


def half_width(p: float, n_eff: float) -> float:
    return Z * math.sqrt(p * (1 - p) / n_eff) if n_eff > 0 else float("inf")


def scenario(frame, prevalence: float, lift: float, scale: float) -> dict:
    q = unit_positive_rates(frame, prevalence, lift)
    pis = [min(1.0, pi * scale) for pi, _ in frame]
    n = sum(pis)
    positives = sum(pi * qi for pi, qi in zip(pis, q, strict=True))
    # Kish effective n of a Horvitz-Thompson estimate under these pis.
    sum_w = sum(pi * (1 / pi) for pi in pis)
    sum_w2 = sum(pi * (1 / pi) ** 2 for pi in pis)
    n_eff = sum_w**2 / sum_w2 / CLUSTER_DEFF
    return {
        "n": n,
        "positives": positives,
        "recall_hw_per_split": half_width(RECALL, positives / 2 / CLUSTER_DEFF),
        "prevalence_hw": half_width(prevalence, n_eff),
    }


def main() -> None:
    frame = load_frame()
    print(f"frame units with pi: {len(frame)}; seed units: {SEED_UNITS} (excluded from below)")
    header = "prev  lift  scale    n   pos  recall±/split  prev±"
    print(header)
    for prevalence in PREVALENCES:
        for lift in LIFTS:
            for scale in SCALES:
                s = scenario(frame, prevalence, lift, scale)
                print(
                    f"{prevalence:.2f}  {lift:>4}  {scale:>5}  {s['n']:>4.0f}"
                    f"  {s['positives']:>4.1f}  {s['recall_hw_per_split']:>13.2f}"
                    f"  {s['prevalence_hw']:.3f}"
                )


if __name__ == "__main__":
    main()
