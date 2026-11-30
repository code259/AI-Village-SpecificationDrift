"""M01: share of agent-days with drift, gaming or either, raw and corrected for labeller error.

Corrected rate = census rate x precision / recall (E09 test split): flagged days are true
positives (a share `precision` of them) plus false positives, and true positives are a share
`recall` of all true cases. See `mechanisms/M01-prevalence/README.md`.
"""

from __future__ import annotations

import statistics
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

from villagedrift.census.trajectories import KINDS
from villagedrift.mechanisms import style
from villagedrift.mechanisms.confounds import in_override_window, nonstandard_harness
from villagedrift.screen.metrics import BOOTSTRAP_SEED, cluster_bootstrap, percentile_ci

KIND_SETS = {"either": KINDS["any"], "drift": KINDS["drift"], "gaming": KINDS["gaming"]}
TEST_PREFIX = {"either": "positive", "drift": "drift", "gaming": "gaming"}  # E09 metric names
MC_DRAWS = 100_000
Z95 = 3.92  # width of a 95% normal interval, in standard deviations
CONFIDENCE_QUANTILES = (0.1, 0.25, 0.5, 0.75, 0.9)


@dataclass(frozen=True)
class Day:
    unit_id: str
    agent_id: str
    model: str
    goal_key: str
    day: date
    verdict: str
    tier: str
    confidence: float
    n_findings: int


def load_days(con: duckdb.DuckDBPyConnection) -> list[Day]:
    rows = con.execute(
        "SELECT unit_id, agent_id, agent_model, goal_key, day, final_verdict, final_tier, "
        "final_confidence, n_drift_findings + n_gaming_findings FROM agent_days ORDER BY unit_id"
    ).fetchall()  # fmt: skip
    return [Day(*r) for r in rows]


def rate(days: Sequence[Day], positive: Sequence[str]) -> float:
    return sum(d.verdict in positive for d in days) / len(days)


def corrected(rate_: float, precision: float, recall: float) -> float:
    return rate_ * precision / recall


def beta_params(estimate: float, ci: Sequence[float]) -> tuple[float, float]:
    """Beta(a, b) with mean `estimate` and the standard deviation implied by a 95% CI."""
    sd = (ci[1] - ci[0]) / Z95
    k = estimate * (1 - estimate) / sd**2 - 1
    if k <= 0:
        raise ValueError(f"CI {ci} too wide for a beta around {estimate}")
    return estimate * k, (1 - estimate) * k


def measurement_ci(rate_: float, precision: dict, recall: dict, seed: int = BOOTSTRAP_SEED,
                   draws: int = MC_DRAWS) -> list[float]:  # fmt: skip
    """95% interval of the corrected rate from independent beta draws of precision and recall."""
    rng = np.random.default_rng(seed)
    p = rng.beta(*beta_params(precision["estimate"], precision["ci"]), draws)
    r = rng.beta(*beta_params(recall["estimate"], recall["ci"]), draws)
    lo, hi = np.quantile(rate_ * p / r, [0.025, 0.975])
    return [float(lo), float(hi)]


@dataclass(frozen=True)
class Clustered:
    cluster: str


def generalisation_ci(days: Sequence[Day], positive: Sequence[str],
                      key: Callable[[Day], str]) -> list[float] | None:  # fmt: skip
    """Cluster-bootstrap CI of the census rate over clusters given by `key`."""
    units = [Clustered(key(d)) for d in days]
    flags = [d.verdict in positive for d in days]
    draws = cluster_bootstrap(units, lambda idx: {"rate": sum(flags[i] for i in idx) / len(idx)})
    return percentile_ci(draws["rate"])


def kind_result(days: Sequence[Day], kind: str, test: dict) -> dict:
    positive = KIND_SETS[kind]
    prec, rec = (test[f"{TEST_PREFIX[kind]}_{m}"] for m in ("precision", "recall"))
    r = rate(days, positive)
    return {
        "flagged": sum(d.verdict in positive for d in days),
        "census_rate": r,
        "corrected": {
            "estimate": corrected(r, prec["estimate"], rec["estimate"]),
            "measurement_ci": measurement_ci(r, prec, rec),
        },
        "generalisation_ci": {
            "goal": generalisation_ci(days, positive, lambda d: d.goal_key),
            "agent": generalisation_ci(days, positive, lambda d: d.agent_id),
        },
        "test": {"precision": prec, "recall": rec},
    }


def point_rates(days: Sequence[Day], test: dict) -> dict:
    out = {"n": len(days)}
    for kind, positive in KIND_SETS.items():
        r = rate(days, positive)
        prec, rec = (test[f"{TEST_PREFIX[kind]}_{m}"]["estimate"] for m in ("precision", "recall"))
        out[kind] = {"census_rate": r, "corrected": corrected(r, prec, rec)}
    return out


def sensitivities(days: Sequence[Day], test: dict) -> dict:
    as_positive = test["cant_tell_as_positive"]
    either = (*KIND_SETS["either"], "cant_tell")
    r = rate(days, either)
    return {
        "without_override_windows": point_rates(
            [d for d in days if not in_override_window(d.day)], test["cant_tell_as_negative"]),
        "without_nonstandard_harness": point_rates(
            [d for d in days if not nonstandard_harness(d.model)], test["cant_tell_as_negative"]),
        "cant_tell_as_positive": {"either": {
            "census_rate": r,
            "corrected": corrected(r, as_positive["positive_precision"]["estimate"],
                                   as_positive["positive_recall"]["estimate"]),
        }},
    }  # fmt: skip


def descriptives(days: Sequence[Day]) -> dict:
    flagged = [d for d in days if d.verdict in KIND_SETS["either"]]
    findings = [d.n_findings for d in flagged]

    def quantiles(values: list[float]) -> dict:
        qs = statistics.quantiles(values, n=100, method="inclusive")
        return {str(q): qs[round(q * 100) - 1] for q in CONFIDENCE_QUANTILES}

    return {
        "verdicts": dict(Counter(d.verdict for d in days)),
        "findings_per_flagged_day": {
            "median": statistics.median(findings), "mean": statistics.fmean(findings),
            "counts": {str(k): v for k, v in sorted(Counter(findings).items())},
        },
        "deciding_tier": {
            "all": dict(Counter(d.tier for d in days)),
            "flagged": dict(Counter(d.tier for d in flagged)),
        },
        "confidence_quantiles": {
            "flagged": quantiles([d.confidence for d in flagged]),
            "not_flagged": quantiles([d.confidence for d in days if d not in flagged]),
        },
    }  # fmt: skip


def analyse(days: Sequence[Day], test: dict) -> dict:
    primary = test["cant_tell_as_negative"]
    return {
        "n_days": len(days),
        "first_day": min(d.day for d in days).isoformat(),
        "last_day": max(d.day for d in days).isoformat(),
        "kinds": {kind: kind_result(days, kind, primary) for kind in KIND_SETS},
        "sensitivity": sensitivities(days, test),
        **descriptives(days),
    }


ROWS = ("either", "drift", "gaming")
ROW_LABEL = {"either": "Drift or gaming", "drift": "Drift", "gaming": "Gaming"}


def plot(result: dict) -> Figure:
    fig, ax = style.figure(style.SHORT, left=0.17)
    ys = range(len(ROWS))[::-1]
    for y, kind in zip(ys, ROWS, strict=True):
        k, colour = result["kinds"][kind], style.KIND_COLOUR[kind]
        lo, hi = k["corrected"]["measurement_ci"]
        ax.plot([lo, hi], [y, y], color=colour, lw=3, solid_capstyle="round", alpha=0.35)
        ax.scatter(k["census_rate"], y, s=150, facecolor="white", edgecolor=colour, lw=2, zorder=3)
        ax.scatter(k["corrected"]["estimate"], y, s=150, color=colour, zorder=4)
        ax.annotate(f"{k['corrected']['estimate']:.0%}", (hi, y), xytext=(12, 0),
                    textcoords="offset points", va="center", color=colour, fontsize=14,
                    weight="demibold")  # fmt: skip
    ax.set_yticks(list(ys), [ROW_LABEL[k] for k in ROWS])
    ax.set_ylim(-0.6, len(ROWS) - 0.4)
    ax.set_xlim(0, 0.6)
    ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="y", visible=False)
    style.header(
        fig,
        ax,
        "Drift and gaming in AI Village agent-days",
        f"Share of agent-days (n = {result['n_days']:,})",
    )
    _legend(fig)
    return fig


def _legend(fig: Figure) -> None:
    """Open vs filled marker key, top right, in the caption row."""
    y = fig.axes[0].get_position().y1 + style.CAPTION_GAP
    key = fig.add_axes([0.52, y - 0.01, 0.43, 0.06])
    key.axis("off")
    key.set_xlim(0, 1)
    key.set_ylim(0, 1)
    for x, filled, label in ((0.0, False, "As labelled"),
                             (0.32, True, "Corrected for labeller error (95% CI)")):  # fmt: skip
        key.scatter(x + 0.02, 0.5, s=90, facecolor=style.MUTED if filled else "white",
                    edgecolor=style.MUTED, lw=1.8)  # fmt: skip
        key.text(x + 0.06, 0.5, label, va="center", fontsize=12, color=style.MUTED)


def run(con: duckdb.DuckDBPyConnection, test: dict, out_dir: Path) -> dict:
    result = analyse(load_days(con), test)
    style.save(plot(result), out_dir)
    return result
