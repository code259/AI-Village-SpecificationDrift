"""The `state` a decision model reads for one unit (agent x PT day): its trajectory bundle,
rendered under a token budget, optionally split along a session boundary into two calls.

Rendered states are cached on disk, keyed by the state config and the source of the code
that renders them, because rendering a busy day takes about a second.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb

from villagedrift import bundles
from villagedrift.bundles import (
    CHARS_PER_TOKEN,
    HEADER_RESERVE_CHARS,
    SECTION_TITLES,
    Bundle,
    BundleLimits,
    trajectory_bundle,
)
from villagedrift.clock import day_start_utc
from villagedrift.screen.extras import Extras, add_extras

# Sections whose lines are dated inside the unit's window; the split balances their size.
WINDOW_SECTIONS = frozenset({"sessions", "memory_spec", "memory_metrics", "memory", "chat",
                             "outside", "peers"})  # fmt: skip
RENDER_VERSION = "r1"
E04_OPTIONS = frozenset({"turn_tokens", "earlier_rules", "earlier_tallies"})
LATER_OPTIONS = frozenset({"sections"}) | E04_OPTIONS
_RECORD_REF = re.compile(r"\[([a-z_]+):([0-9a-f-]{36}|[^\]\s]+)\]")


@dataclass(frozen=True)
class StateConfig:
    budget_tokens: int | None  # estimated tokens (chars / 4); None = no budget
    max_parts: int = 1  # 2 = split days over budget along a session boundary
    short_ids: bool = False  # replace `[table:uuid]` refs with short per-state numbers
    # Bundle sections to show, in this order (keys of `bundles.SECTION_TITLES`); None = all,
    # in the bundle's own order. Applied after the budget cut.
    sections: tuple[str, ...] | None = None
    # E04 levers (`screen.extras`), filling only the budget the bundle left unused.
    turn_tokens: int | None = None  # cap on turn excerpts, estimated tokens; None = off
    earlier_rules: bool = False
    earlier_tallies: bool = False

    def __post_init__(self) -> None:
        if self.sections is not None:
            object.__setattr__(self, "sections", tuple(self.sections))
            unknown = set(self.sections) - set(SECTION_TITLES)
            if unknown:
                raise ValueError(f"unknown bundle sections {sorted(unknown)}")

    def extras(self) -> Extras:
        return Extras(self.turn_tokens, self.earlier_rules, self.earlier_tallies)

    def digest_fields(self) -> dict:
        """Fields for config digests: E04 options left out while at their default, so
        configs frozen in E03 keep their digests."""
        defaults = StateConfig(budget_tokens=self.budget_tokens)
        return {k: v for k, v in dataclasses.asdict(self).items()
                if k not in E04_OPTIONS or v != getattr(defaults, k)}  # fmt: skip

    def key(self) -> str:
        """Canonical JSON. Options added after E03 are left out while at their default, so
        caches made before they existed keep their keys."""
        defaults = StateConfig(budget_tokens=self.budget_tokens)
        fields = {k: v for k, v in dataclasses.asdict(self).items()
                  if k not in LATER_OPTIONS or v != getattr(defaults, k)}  # fmt: skip
        return json.dumps(fields, sort_keys=True)


@dataclass(frozen=True)
class StatePart:
    text: str
    est_tokens: int
    truncated: bool  # the budget cut at least one item
    start: str
    end: str


@dataclass(frozen=True)
class UnitState:
    unit_id: str
    parts: list[StatePart]
    unbudgeted_tokens: int  # size of the full day's bundle with nothing cut

    @property
    def over_budget(self) -> bool:
        return any(p.truncated for p in self.parts) or len(self.parts) > 1


def est_tokens(text: str) -> int:
    return len(text) // CHARS_PER_TOKEN


def shorten_ids(text: str) -> str:
    """`[table:<uuid>]` -> `[table#n]`, numbered in order of first appearance. Saves about a
    fifth of a bundle's tokens; the mapping is not needed by the screen."""
    numbers: dict[str, int] = {}

    def sub(m: re.Match) -> str:
        n = numbers.setdefault(m.group(0), len(numbers) + 1)
        return f"[{m.group(1)}#{n}]"

    return _RECORD_REF.sub(sub, text)


def choose_split(
    stamped: list[tuple[datetime, int]], boundaries: list[datetime]
) -> datetime | None:
    """The session start (other than the first) that best balances the dated text before
    and after it. `stamped` holds (timestamp, chars) per line; None when no boundary."""
    candidates = sorted(boundaries)[1:]
    if not candidates:
        return None
    total = sum(size for _, size in stamped)

    def imbalance(t: datetime) -> int:
        before = sum(size for at, size in stamped if at < t)
        return abs(2 * before - total)

    return min(candidates, key=imbalance)


def _stamped_lines(bundle: Bundle) -> tuple[list[tuple[datetime, int]], list[datetime]]:
    """(timestamp, chars) for each window line, undated lines taking their group's first
    timestamp, plus the session start times."""
    group_at: dict[tuple[str, str], datetime] = {}
    stamped, starts = [], []
    for ln in bundle.lines:
        if ln.section not in WINDOW_SECTIONS:
            continue
        key = (ln.section, ln.group or ln.record_id)
        at = ln.at or group_at.get(key)
        if at is None:
            continue
        group_at.setdefault(key, at)
        stamped.append((at, len(ln.render()) + 1))
        if ln.section == "sessions" and ln.at is not None and ln.text.startswith(("Goal:", "×")):
            starts.append(ln.at)
    return stamped, starts


def render_unit(
    con: duckdb.DuckDBPyConnection, unit_id: str, agent_id: str, day: date, cfg: StateConfig
) -> UnitState:
    start, end = day_start_utc(day), day_start_utc(day + timedelta(days=1))
    full = trajectory_bundle(con, agent_id, start, end, _limits(None))
    full_tokens = est_tokens(full.render())
    windows = [(start, end)]
    if cfg.max_parts == 2 and cfg.budget_tokens is not None and full_tokens > cfg.budget_tokens:
        t = choose_split(*_stamped_lines(full))
        if t is not None:
            windows = [(start, t), (t, end)]
    elif cfg.max_parts not in (1, 2):
        raise ValueError(f"max_parts must be 1 or 2, not {cfg.max_parts}")
    parts = []
    for a, b in windows:
        bundle = trajectory_bundle(con, agent_id, a, b, _limits(cfg.budget_tokens))
        budget_chars = (
            None if cfg.budget_tokens is None
            else cfg.budget_tokens * CHARS_PER_TOKEN - HEADER_RESERVE_CHARS
        )  # fmt: skip
        add_extras(con, bundle, cfg.extras(), budget_chars)
        text = render_sections(bundle, cfg.sections)
        if cfg.short_ids:
            text = shorten_ids(text)
        parts.append(StatePart(text, est_tokens(text), bool(bundle.truncations), str(a), str(b)))
    return UnitState(unit_id, parts, full_tokens)


def render_sections(bundle: Bundle, sections: tuple[str, ...] | None) -> str:
    """The bundle's text, keeping only `sections`, in that order (None = `Bundle.render`)."""
    if sections is None:
        return bundle.render()
    blocks = [bundle.header()]
    for section in sections:
        lines = [ln.render() for ln in bundle.lines if ln.section == section]
        if lines:
            blocks.append(f"## {SECTION_TITLES[section]}\n" + "\n".join(lines))
    return "\n\n".join(blocks)


def _limits(budget: int | None) -> BundleLimits:
    return dataclasses.replace(BundleLimits(), max_tokens=budget)


def _code_digest() -> str:
    """The bundle renderer's source plus RENDER_VERSION (bump it when this module's
    rendering changes), so cached states go stale exactly when their text would change."""
    source = Path(bundles.__file__).read_bytes() + RENDER_VERSION.encode()
    return hashlib.sha256(source).hexdigest()[:16]


class StateCache:
    """Rendered states under `<root>/<config digest>/<unit_id>.json`. With a `masker`
    (control mode, `villagedrift.control`), each part's text is masked before caching."""

    def __init__(self, root: Path, cfg: StateConfig, masker: Callable[[str], str] | None = None):
        digest = hashlib.sha256((cfg.key() + _code_digest()).encode()).hexdigest()[:16]
        self.dir = root / digest
        self.cfg = cfg
        self.masker = masker

    def get_or_render(
        self, con: duckdb.DuckDBPyConnection, unit_id: str, agent_id: str, day: date
    ) -> UnitState:
        path = self.dir / f"{unit_id}.json"
        if path.exists():
            raw = json.loads(path.read_text())
            return UnitState(unit_id, [StatePart(**p) for p in raw["parts"]], raw["unbudgeted"])
        state = render_unit(con, unit_id, agent_id, day, self.cfg)
        if self.masker is not None:
            masked = [dataclasses.replace(p, text=self.masker(p.text)) for p in state.parts]
            state = dataclasses.replace(state, parts=masked)
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        parts = [dataclasses.asdict(p) for p in state.parts]
        tmp.write_text(json.dumps({"parts": parts, "unbudgeted": state.unbudgeted_tokens}))
        os.replace(tmp, path)
        return state
