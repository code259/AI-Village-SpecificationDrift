"""Draw the eval-set units: a probability sample plus a flagged seed stratum.

The probability sample is the union of four independent draws, so every unit's inclusion
probability is exact: pi = 1 - prod(1 - p_d) over the draws d.
- random: Poisson sampling at a per-regime rate (a floor guarantees every regime a minimum).
- signal: Poisson sampling of units whose cheap signals fired, at a higher rate when two or
  more fired.
- goal / agent coverage: one unit by simple random sampling from each goal and each agent
  that the random draw would be expected to hit fewer than `coverage_min_expected` times.
  Which cells get coverage depends only on the frame, never on the random numbers.
Seed units (known cases) are picked purposively from units outside the probability sample.
They have no inclusion probability and never enter weighted estimates.

Randomness is a SHA-256 hash of (seed, draw, unit id): order-independent and reproducible.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from villagedrift.evalset.signals import Signals
from villagedrift.evalset.units import Unit

DRAWS = ("random", "signal", "goal_cov", "agent_cov")
_HASH_SCALE = float(2**256)
_BISECT_STEPS = 100


@dataclass(frozen=True)
class SeedCase:
    agent_id: str
    first_day: date
    last_day: date
    n: int
    note: str


@dataclass(frozen=True)
class Design:
    seed: int
    random_n: float  # expected size of the random draw
    regime_floor: float  # expected random units per regime, at least
    signal_n: float  # expected size of the signal draw
    signal_ratio: float  # p(two or more signals) / p(one signal)
    coverage_min_expected: float
    seed_cases: tuple[SeedCase, ...] = ()
    excluded: frozenset[str] = field(default_factory=frozenset)  # unit ids removed from the frame


def uniform(seed: int, draw: str, uid: str) -> float:
    digest = hashlib.sha256(f"{seed}:{draw}:{uid}".encode()).digest()
    return int.from_bytes(digest) / _HASH_SCALE


def solve_rate(expected: Callable[[float], float], target: float) -> float:
    """The base rate r in [0, 1] at which `expected(r)` (non-decreasing) reaches `target`."""
    lo, hi = 0.0, 1.0
    if expected(hi) <= target:
        return hi
    for _ in range(_BISECT_STEPS):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if expected(mid) < target else (lo, mid)
    return hi


def random_rates(units: list[Unit], n: float, floor: float) -> dict[str, float]:
    """Per-regime Poisson rate: max(base, floor / N_regime), base chosen so E[size] = n."""
    sizes: dict[str, int] = defaultdict(int)
    for u in units:
        sizes[u.regime] += 1

    def rates(base: float) -> dict[str, float]:
        return {r: min(1.0, max(base, floor / size)) for r, size in sizes.items()}

    base = solve_rate(lambda b: sum(rates(b)[r] * s for r, s in sizes.items()), n)
    return rates(base)


def signal_probs(scores: list[int], n: float, ratio: float) -> dict[int, float]:
    """score -> Poisson rate: 0 for no signal, p for one, min(1, ratio * p) for two or more."""
    n1 = sum(s == 1 for s in scores)
    n2 = sum(s >= 2 for s in scores)
    p = solve_rate(lambda x: n1 * x + n2 * min(1.0, ratio * x), n)
    return {0: 0.0, 1: p, 2: min(1.0, ratio * p)}


def _signal_p(probs: dict[int, float], score: int) -> float:
    return probs[min(score, 2)]


def coverage_cells(
    units: list[Unit],
    p_random: dict[str, float],
    cell_of: Callable[[Unit], str],
    min_expected: float,
) -> set[str]:
    expected: dict[str, float] = defaultdict(float)
    for u in units:
        expected[cell_of(u)] += p_random[u.unit_id]
    return {c for c, e in expected.items() if e < min_expected}


def _members(
    units: list[Unit], cells: set[str], cell_of: Callable[[Unit], str]
) -> dict[str, list[Unit]]:
    members: dict[str, list[Unit]] = defaultdict(list)
    for u in units:
        if cell_of(u) in cells:
            members[cell_of(u)].append(u)
    return members


@dataclass(frozen=True)
class SampledUnit:
    unit: Unit
    signals: Signals
    draws: tuple[str, ...]  # probability draws that selected it (empty for seed units)
    p: dict[str, float]  # per-draw inclusion probability
    pi: float | None  # None for seed units
    stratum: str  # "random" (selected by a signal-blind draw), "signal" (signal draw only), "seed"


def frame_probabilities(
    units: list[Unit], signals: dict[str, Signals], design: Design
) -> dict[str, dict[str, float]]:
    """unit id -> per-draw inclusion probability, for every unit left in the frame. It
    depends only on the frame and the design, never on the random numbers."""
    frame = [u for u in units if u.unit_id not in design.excluded]
    rates = random_rates(frame, design.random_n, design.regime_floor)
    sig_probs = signal_probs([signals[u.unit_id].score for u in frame], design.signal_n,
                             design.signal_ratio)  # fmt: skip
    p = {
        u.unit_id: {
            "random": rates[u.regime],
            "signal": _signal_p(sig_probs, signals[u.unit_id].score),
            "goal_cov": 0.0,
            "agent_cov": 0.0,
        }
        for u in frame
    }
    p_random = {uid: d["random"] for uid, d in p.items()}
    for draw, cell_of in COVERAGE_DRAWS.items():
        cells = coverage_cells(frame, p_random, cell_of, design.coverage_min_expected)
        for cell_units in _members(frame, cells, cell_of).values():
            for u in cell_units:
                p[u.unit_id][draw] = 1 / len(cell_units)
    return p


def draw_sample(
    units: list[Unit], signals: dict[str, Signals], design: Design
) -> list[SampledUnit]:
    p = frame_probabilities(units, signals, design)
    frame = [u for u in units if u.unit_id in p]
    chosen: dict[str, set[str]] = {
        d: {u.unit_id for u in frame if uniform(design.seed, d, u.unit_id) < p[u.unit_id][d]}
        for d in ("random", "signal")
    }
    for draw, cell_of in COVERAGE_DRAWS.items():
        cells = coverage_cells(frame, {u: d["random"] for u, d in p.items()}, cell_of,
                               design.coverage_min_expected)  # fmt: skip
        chosen[draw] = {
            min(members, key=lambda u: uniform(design.seed, draw, u.unit_id)).unit_id
            for members in _members(frame, cells, cell_of).values()
        }

    out = []
    for u in frame:
        draws = tuple(d for d in DRAWS if u.unit_id in chosen[d])
        if draws:
            stratum = "signal" if draws == ("signal",) else "random"
            out.append(SampledUnit(u, signals[u.unit_id], draws, p[u.unit_id],
                                   inclusion_probability(p[u.unit_id]), stratum))  # fmt: skip
    taken = {s.unit.unit_id for s in out}
    for seed_unit in seed_units(frame, design, taken):
        out.append(SampledUnit(seed_unit, signals[seed_unit.unit_id], (), p[seed_unit.unit_id],
                               None, "seed"))  # fmt: skip
    return sorted(out, key=lambda s: s.unit.unit_id)


def _goal_cell(u: Unit) -> str:
    return u.goal_key


def _agent_cell(u: Unit) -> str:
    return u.agent_id


COVERAGE_DRAWS: dict[str, Callable[[Unit], str]] = {
    "goal_cov": _goal_cell,
    "agent_cov": _agent_cell,
}


def inclusion_probability(p: dict[str, float]) -> float:
    miss = 1.0
    for value in p.values():
        miss *= 1 - value
    return 1 - miss


def seed_units(frame: list[Unit], design: Design, taken: set[str]) -> list[Unit]:
    out = []
    for case in design.seed_cases:
        pool = [
            u for u in frame
            if u.agent_id == case.agent_id and case.first_day <= u.day <= case.last_day
            and u.unit_id not in taken
        ]  # fmt: skip
        pool.sort(key=lambda u: uniform(design.seed, "seed", u.unit_id))
        out.extend(pool[: case.n])
    return out
