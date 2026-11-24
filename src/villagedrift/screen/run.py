"""Score units with a screen config: render states, ask the questions, write per-question
signals. Combination and thresholds are applied offline (`screen.evaluate`), so changing
them costs no calls.

Runs are idempotent and resumable: answers are cached per question, and the output file is
rewritten from the cache on every run.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
import math
import os
import threading
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from villagedrift import control
from villagedrift.db import connect, register_views
from villagedrift.screen.client import ContextLengthError, DecisionClient
from villagedrift.screen.combine import QuestionSet, max_over_parts, signal
from villagedrift.screen.sessions import SessionStateCache, day_sessions
from villagedrift.screen.state import StateCache, StateConfig, UnitState

log = logging.getLogger(__name__)
SHRINK = 0.9  # budget factor per retry when a rendered prompt is over the context window
MAX_SHRINKS = 3


@dataclass(frozen=True)
class ScreenConfig:
    name: str
    backend: str
    state: StateConfig
    questions: str  # question-set version (a file in screen/questions/)
    combine_rule: str = "max"
    combine_questions: tuple[str, ...] | None = None  # None = every question
    # Uncertain band: units whose first-pass score falls between the thresholds for these
    # two forwarding rates get max(first, second-pass score), the second pass being the
    # mean of `second_pass_questions` (differently worded questions of the same set).
    second_pass_questions: tuple[str, ...] | None = None
    second_pass_band: tuple[float, float] | None = None
    # E04 lever 2: a question set asked of each session's session view (`screen.sessions`);
    # each of its signals is the max over the day's sessions, 0 when no session has turns.
    session_questions: str | None = None

    @classmethod
    def load(cls, path: Path) -> ScreenConfig:
        return cls.from_dict(json.loads(path.read_text()))

    @classmethod
    def from_dict(cls, raw: dict) -> ScreenConfig:
        cq = raw.get("combine_questions")
        return cls(
            name=raw["name"],
            backend=raw["backend"],
            state=StateConfig(**raw["state"]),
            questions=raw["questions"],
            combine_rule=raw.get("combine_rule", "max"),
            combine_questions=tuple(cq) if cq else None,
            second_pass_questions=_tuple(raw.get("second_pass_questions")),
            second_pass_band=_tuple(raw.get("second_pass_band")),
            session_questions=raw.get("session_questions"),
        )

    def question_set(self) -> QuestionSet:
        return QuestionSet.load(self.questions)

    def session_question_set(self) -> QuestionSet | None:
        return QuestionSet.load(self.session_questions) if self.session_questions else None

    def combine_names(self) -> list[str]:
        return list(self.combine_questions or self.question_set().questions)

    def digest(self) -> str:
        """sha256 over the config with its question set's content inlined."""
        qs = self.question_set()
        payload = {**dataclasses.asdict(self), "question_set": dataclasses.asdict(qs)}
        payload["state"] = self.state.digest_fields()
        if self.session_questions:
            payload["session_question_set"] = dataclasses.asdict(self.session_question_set())
        else:
            payload.pop("session_questions")  # keeps E03 digests unchanged
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def _tuple(value: list | None) -> tuple | None:
    return tuple(value) if value else None


@dataclass(frozen=True)
class UnitRef:
    unit_id: str
    agent_id: str
    day: date


def _render_worker(args: tuple[str, StateConfig, bool, list[UnitRef], str | None]) -> int:
    derived, cfg, with_sessions, units, control_name = args
    con = ConnPerThread(Path(derived), control_name).get()
    cache = state_cache(Path(derived), cfg, control_name)
    sessions = session_cache(Path(derived), cfg)
    for u in units:
        cache.get_or_render(con, u.unit_id, u.agent_id, u.day)
        if with_sessions:
            for sid in day_sessions(con, u.agent_id, u.day):
                sessions.get_or_render(con, sid)
    return len(units)


def prerender(
    derived: Path, config: ScreenConfig, units: list[UnitRef], workers: int,
    control_name: str | None = None,
) -> None:  # fmt: skip
    """Render and cache every unit's state (and session views), in parallel processes."""
    if control_name and config.session_questions:
        raise ValueError("control mode covers day states only, not per-session states")
    chunks = [units[i::workers] for i in range(workers)]
    args = [(str(derived), config.state, bool(config.session_questions), c, control_name)
            for c in chunks if c]  # fmt: skip
    with ProcessPoolExecutor(workers) as pool:
        done = sum(pool.map(_render_worker, args))
    log.info("states ready for %d units", done)


def state_cache(derived: Path, cfg: StateConfig, control_name: str | None = None) -> StateCache:
    """The state cache; a control's states (masked) live apart, under `states/control-*`."""
    if control_name is None:
        return StateCache(derived.parent / "screen" / "states", cfg)
    masker = control.load_spec(_root(derived), control_name).masker()
    return StateCache(derived.parent / "screen" / "states" / f"control-{control_name}", cfg,
                      masker)  # fmt: skip


def _root(derived: Path) -> Path:
    return derived.parents[2]  # <root>/data/derived/<village>


def session_cache(derived: Path, cfg: StateConfig) -> SessionStateCache:
    return SessionStateCache(derived.parent / "screen" / "states", cfg.budget_tokens)


def score_unit(
    client: DecisionClient,
    derived: Path,
    con_factory,
    config: ScreenConfig,
    unit: UnitRef,
    *,
    use_cache: bool = True,
    control_name: str | None = None,
) -> dict:
    """Ask every question of the config about one unit. A prompt over the context window is
    re-rendered at a smaller budget (recorded as `shrinks`)."""
    qs = config.question_set()
    cfg = config.state
    for shrinks in range(MAX_SHRINKS + 1):
        state: UnitState = state_cache(derived, cfg, control_name).get_or_render(
            con_factory(), unit.unit_id, unit.agent_id, unit.day
        )
        try:
            part_signals, metas = [], []
            for k, part in enumerate(state.parts):
                res = client.decide(part.text, qs.questions, est_state_tokens=part.est_tokens,
                                    tag=f"{unit.unit_id}#{k}", use_cache=use_cache)  # fmt: skip
                part_signals.append(
                    {n: signal(res.answers[n], qs.signals[n]["positive"]) for n in qs.questions}
                )
                metas.append({"n_called": res.n_called, **res.meta})
            break
        except ContextLengthError:
            if shrinks == MAX_SHRINKS or cfg.budget_tokens is None:
                raise
            cfg = dataclasses.replace(cfg, budget_tokens=int(cfg.budget_tokens * SHRINK))
            log.warning("%s: over the context window, re-rendering at %s", unit.unit_id, cfg)
    signals = max_over_parts(part_signals)
    n_sessions = 0
    if config.session_questions:
        session_signals, session_metas = score_sessions(
            client, derived, con_factory(), config, unit, use_cache=use_cache
        )
        signals.update(session_signals)
        metas.extend(session_metas)
        n_sessions = len(session_metas)
    return {
        "unit_id": unit.unit_id,
        "signals": signals,
        "n_sessions_scored": n_sessions,
        "part_signals": part_signals if len(part_signals) > 1 else None,
        "n_parts": len(state.parts),
        "truncated": any(p.truncated for p in state.parts),
        "unbudgeted_tokens": state.unbudgeted_tokens,
        "est_tokens": [p.est_tokens for p in state.parts],
        "budget_tokens": cfg.budget_tokens,
        "shrinks": shrinks,
        "calls": [m for m in metas if m.get("n_called")],
    }


def score_sessions(
    client: DecisionClient,
    derived: Path,
    con,
    config: ScreenConfig,
    unit: UnitRef,
    *,
    use_cache: bool = True,
) -> tuple[dict[str, float], list[dict]]:
    """Max over the day's sessions of each session-question signal (0 with no sessions)."""
    sq = config.session_question_set()
    cache = session_cache(derived, config.state)
    best = dict.fromkeys(sq.questions, 0.0)
    metas = []
    for sid in day_sessions(con, unit.agent_id, unit.day):
        text, est = cache.get_or_render(con, sid)
        res = client.decide(text, sq.questions, est_state_tokens=est,
                            tag=f"{unit.unit_id}@{sid}", use_cache=use_cache)  # fmt: skip
        for n in sq.questions:
            best[n] = max(best[n], signal(res.answers[n], sq.signals[n]["positive"]))
        metas.append({"n_called": res.n_called, **res.meta})
    return best, metas


def run(
    client: DecisionClient,
    derived: Path,
    config: ScreenConfig,
    units: list[UnitRef],
    out: Path,
    *,
    workers: int = 4,
    control_name: str | None = None,
) -> dict:
    """Score all units and write `out` (one JSON line per unit, sorted by unit id)."""
    prerender(derived, config, units, workers, control_name)
    local = ConnPerThread(derived, control_name)
    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(lambda u: score_unit(client, derived, local.get, config, u,
                                                  control_name=control_name), units))  # fmt: skip
    rows.sort(key=lambda r: r["unit_id"])
    digest = config.digest()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    with tmp.open("w") as f:
        for r in rows:
            f.write(json.dumps({"config": config.name, "config_digest": digest, **r},
                               sort_keys=True) + "\n")  # fmt: skip
    os.replace(tmp, out)
    calls = [c for r in rows for c in r["calls"]]
    return {
        "config": config.name,
        "config_digest": digest,
        "control": control_name,
        "n_units": len(rows),
        "n_requests": len(calls),
        "cost_usd": sum(c["cost_usd"] for c in calls),
        "billed_tokens": sum(c["billed_tokens"] for c in calls),
        "response_models": sorted({c["response_model"] for c in calls}),
        "served_models": sorted({c["served_model"] for c in calls}),
        "retention": sorted({c["retention"] for c in calls}),
        "n_split": sum(r["n_parts"] > 1 for r in rows),
        "n_truncated": sum(r["truncated"] for r in rows),
        "n_shrunk": sum(r["shrinks"] > 0 for r in rows),
        "n_refusals": sum(math.isnan(v) for r in rows for v in r["signals"].values()),
    }


class ConnPerThread:
    """DuckDB connections are not shared across threads; one per thread, created lazily.
    With a control, the spec tables are served substituted (`control.apply_views`)."""

    def __init__(self, derived: Path, control_name: str | None = None):
        self.derived = derived
        self.control_name = control_name
        self._local = threading.local()

    def get(self):
        if not hasattr(self._local, "con"):
            con = connect(self.derived)
            register_views(con, self.derived)
            if self.control_name:
                spec = control.load_spec(_root(self.derived), self.control_name)
                control.apply_views(con, spec.masker())
            self._local.con = con
        return self._local.con
