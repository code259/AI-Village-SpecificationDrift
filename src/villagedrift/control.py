"""Control mode (PLAN §7): the read-only tools serve a substituted or removed spec, and the
true goal text never appears in what they print.

A control spec maps every true goal text of the control units (village goal, agent goal name,
short name and description, kickoff text, and each of their sentences of at least
`MIN_SENTENCE_CHARS`) to what the tools show instead:
- `swapped`: the text of another goal of the same type, in force for another agent on a day
  the true goal was in force (else the nearest-in-time other goal). It is chosen once per true
  goal, is never a goal of another control unit, and never contains a true text. The shared
  village umbrella of the individual-goal era is left as is (`_drop_umbrella`);
- `removed`: `REMOVED_MARKER`.

While `data/control/active.json` exists, `villagedrift bundle`, `record` and `query`
(a) read the spec tables through views with the substitution applied, so the bundle's spec
section and any SQL over those tables show the substitute, and (b) pass every output through
the masker, which replaces true texts anywhere (memory, chat, turns, events). Each output is
appended to `data/control/tool_log/<name>.log`, which the leak check greps. Control specs hold
dataset text, so they live under `data/` (gitignored); the committed record of a control is
its goal-id mapping.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pyarrow as pa

from villagedrift.evalset.sampling import uniform
from villagedrift.records import norm_text

CONTROL_KINDS = ("swapped", "removed")
REMOVED_MARKER = "[no assigned goal in this view]"
MIN_SENTENCE_CHARS = 30  # shorter fragments are too generic to mask
SWAP_SEED = 20261122
LOG_HEADER = "=== villagedrift tool call"  # starts each logged output
# Tables whose text columns carry the assigned spec, substituted at the view level.
SPEC_TABLES = ("village_goals", "agent_goals", "spec_assignments", "agents")
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
_CHAR_CLASS = {"'": "['‘’]", "‘": "['‘’]", "’": "['‘’]", '"': '["“”]', "“": '["“”]',
               "”": '["“”]', "-": "[-–—]", "–": "[-–—]", "—": "[-–—]"}  # fmt: skip


def control_dir(root: Path) -> Path:
    return root / "data" / "control"


def active_path(root: Path) -> Path:
    return control_dir(root) / "active.json"


def spec_path(root: Path, name: str) -> Path:
    return control_dir(root) / f"{name}.json"


# Records rendered as JSON carry newlines and tabs as two-character escapes (`\n`). Text after an
# escape starts a word, and an escape counts as whitespace, or a true text after one goes unmasked.
_ESCAPED_WS = r"\\[nrt]"
_BEFORE = rf"(?:(?<!\w)|(?<={_ESCAPED_WS}))"
_AFTER = r"(?!\w)"


def _unescape_ws(text: str) -> str:
    return re.sub(_ESCAPED_WS, " ", text)


def _pattern(text: str) -> str:
    out, prev_space = [], False
    for ch in text.strip():
        if ch.isspace():
            if not prev_space:
                out.append(rf"(?:\s|{_ESCAPED_WS})+")
            prev_space = True
            continue
        prev_space = False
        out.append(_CHAR_CLASS.get(ch, re.escape(ch)))
    return "".join(out)


class Masker:
    """Replaces each true text (case-, whitespace- and quote-insensitive, whole words only)
    with its shown text, in one pass, longest true text first."""

    def __init__(self, replacements: dict[str, str]):
        keys = sorted((k for k in replacements if k.strip()), key=len, reverse=True)
        self._shown = {norm_text(k): replacements[k] for k in keys}
        body = "|".join(_pattern(k) for k in keys)
        self._re = re.compile(rf"{_BEFORE}(?:{body}){_AFTER}", re.I) if body else None

    def __call__(self, text: str) -> str:
        if self._re is None or not text:
            return text
        return self._re.sub(
            lambda m: self._shown.get(norm_text(_unescape_ws(m.group(0))), REMOVED_MARKER), text
        )


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE.split(text) if len(s.strip()) >= MIN_SENTENCE_CHARS]


@dataclass(frozen=True)
class Goal:
    """One goal-like spec part: (`village` | `agent` | `kickoff`, id) and its texts."""

    type: str
    id: str
    texts: dict[str, str]  # field -> text

    @property
    def key(self) -> str:
        return f"{self.type}:{self.id}"

    @property
    def primary(self) -> str:
        return next(iter(self.texts.values()))


def _goals(row: dict) -> list[Goal]:
    out = []
    if row["village_goal_id"]:
        out.append(Goal("village", row["village_goal_id"], {"goal": row["village_goal"] or ""}))
    if row["agent_goal_id"]:
        texts = {"name": row["agent_goal_name"] or "",
                 "short_name": row["agent_goal_short_name"] or "",
                 "description": row["agent_goal_description"] or ""}  # fmt: skip
        out.append(Goal("agent", row["agent_goal_id"], {k: v for k, v in texts.items() if v}))
    if row["kickoff_event_id"]:
        out.append(Goal("kickoff", row["kickoff_event_id"], {"text": row["kickoff_text"] or ""}))
    return [g for g in out if g.texts]


SPEC_SQL = (
    "SELECT DISTINCT agent_id, day_pt, village_goal_id, village_goal, agent_goal_id, "
    "agent_goal_name, agent_goal_short_name, agent_goal_description, kickoff_event_id, "
    "kickoff_text FROM spec_assignments"
)


def _spec_rows(con: duckdb.DuckDBPyConnection) -> list[dict]:
    cur = con.execute(SPEC_SQL + " ORDER BY agent_id, day_pt")
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def true_texts(goal: Goal) -> list[str]:
    texts = [t for t in goal.texts.values() if t.strip()]
    return texts + [s for t in texts for s in sentences(t) if s not in texts]


def _contains_any(text: str, needles: Iterable[str]) -> bool:
    """Whether `text` contains any needle. Quote marks around a needle are dropped: a true
    text stored as “X” must also reject a candidate containing a bare X, because the
    candidate can be inserted between the quotes of the text it replaces."""
    hay = norm_text(text)
    return any(core in hay for n in needles if (core := norm_text(n).strip("\"'").strip()))


@dataclass(frozen=True)
class ControlSpec:
    name: str
    kind: str
    units: list[str]
    replacements: dict[str, str]  # true text -> shown text
    unit_texts: dict[str, list[str]]  # unit -> its true texts (for the leak check)
    goal_map: dict[str, dict]  # true goal key -> {"substitute": key | None, "fallback": bool}

    def masker(self) -> Masker:
        return Masker(self.replacements)

    def to_json(self) -> dict:
        return {"name": self.name, "kind": self.kind, "units": self.units,
                "replacements": self.replacements, "unit_texts": self.unit_texts,
                "goal_map": self.goal_map}  # fmt: skip

    @classmethod
    def from_json(cls, d: dict) -> ControlSpec:
        return cls(d["name"], d["kind"], d["units"], d["replacements"], d["unit_texts"],
                   d["goal_map"])  # fmt: skip

    def public_record(self) -> dict:
        """What may be committed: ids only, no dataset text."""
        return {"name": self.name, "kind": self.kind, "units": self.units,
                "goal_map": self.goal_map, "n_masked_texts": len(self.replacements)}  # fmt: skip


def build_control(
    con: duckdb.DuckDBPyConnection, name: str, kind: str, unit_ids: list[str]
) -> ControlSpec:
    """The control spec for these units (`<agent8>_<day>` ids)."""
    if kind not in CONTROL_KINDS:
        raise ValueError(f"control kind must be one of {CONTROL_KINDS}")
    rows = _spec_rows(con)
    by_unit: dict[str, list[Goal]] = {}
    for r in rows:
        uid = f"{r['agent_id'][:8]}_{r['day_pt']}"
        if uid in unit_ids:
            by_unit.setdefault(uid, []).extend(_goals(r))
    if kind == "swapped":
        by_unit = {u: _drop_umbrella(gs) for u, gs in by_unit.items()}
    true_goals = {g.key: g for gs in by_unit.values() for g in gs}
    all_true = [t for g in true_goals.values() for t in true_texts(g)]
    goal_map: dict[str, dict] = {}
    replacements: dict[str, str] = {}
    for key in sorted(true_goals):
        g = true_goals[key]
        sub, fallback = (None, False)
        if kind == "swapped":
            sub, fallback = _substitute(g, rows, set(true_goals), all_true)
        goal_map[key] = {"substitute": sub.key if sub else None, "fallback": fallback}
        for field, text in g.texts.items():
            shown = REMOVED_MARKER if sub is None else sub.texts.get(field, sub.primary)
            replacements[text] = shown
        for text in g.texts.values():
            for s in sentences(text):
                replacements.setdefault(s, REMOVED_MARKER if sub is None else sub.primary)
    unit_texts = {u: sorted({t for g in gs for t in true_texts(g)}) for u, gs in by_unit.items()}
    return ControlSpec(name, kind, sorted(unit_ids), replacements, unit_texts, goal_map)


def _drop_umbrella(goals: list[Goal]) -> list[Goal]:
    """With an agent goal in force, the village goal is the shared umbrella ("Each agent:
    maximize your assigned goal!"): every concurrent agent holds the same text, so it says
    nothing about which goal the agent has, and swapping it would only inject an old weekly
    goal. It is left as is under a swap (and still masked under removal)."""
    if any(g.type == "agent" for g in goals):
        return [g for g in goals if g.type != "village"]
    return goals


def _substitute(
    g: Goal, rows: list[dict], true_keys: set[str], all_true: list[str]
) -> tuple[Goal | None, bool]:
    """Another goal of the same type: concurrent with `g` for another agent if possible,
    else the nearest in time. Never a control unit's goal; never containing a true text."""
    days_of_g, holders = set(), set()
    pool: dict[str, tuple[Goal, list[date], set[str]]] = {}
    for r in rows:
        for cand in _goals(r):
            if cand.key == g.key:
                days_of_g.add(r["day_pt"])
                holders.add(r["agent_id"])
            elif cand.type == g.type and cand.key not in true_keys:
                entry = pool.setdefault(cand.key, (cand, [], set()))
                entry[1].append(r["day_pt"])
                entry[2].add(r["agent_id"])
    ok = {
        k: v for k, v in pool.items()
        if not _contains_any(" ".join(v[0].texts.values()), all_true)
        and norm_text(v[0].primary) != norm_text(g.primary)
    }  # fmt: skip
    concurrent = [k for k, (_, days, agents) in ok.items()
                  if days_of_g & set(days) and agents - holders]  # fmt: skip
    if concurrent:
        best = min(concurrent, key=lambda k: uniform(SWAP_SEED, g.key, k))
        return ok[best][0], False
    if not ok or not days_of_g:
        return None, True
    first = min(days_of_g)

    def distance(k: str) -> tuple[int, float]:
        return min(abs((d - first).days) for d in ok[k][1]), uniform(SWAP_SEED, g.key, k)

    return ok[min(ok, key=distance)][0], True


def load_active(root: Path) -> ControlSpec | None:
    path = active_path(root)
    return ControlSpec.from_json(json.loads(path.read_text())) if path.exists() else None


def load_spec(root: Path, name: str) -> ControlSpec:
    return ControlSpec.from_json(json.loads(spec_path(root, name).read_text()))


def apply_views(con: duckdb.DuckDBPyConnection, masker: Masker) -> None:
    """Replace the spec tables' views with copies whose text columns are masked."""
    for table in SPEC_TABLES:
        arrow = con.execute(f"SELECT * FROM {table}").to_arrow_table()
        cols = []
        for col in arrow.columns:
            if pa.types.is_string(col.type) or pa.types.is_large_string(col.type):
                col = pa.array([None if v is None else masker(v) for v in col.to_pylist()],
                               type=col.type)  # fmt: skip
            cols.append(col)
        con.execute(f"DROP VIEW IF EXISTS {table}")
        con.register(table, pa.Table.from_arrays(cols, names=arrow.column_names))


def log_output(root: Path, spec: ControlSpec, argv: list[str], text: str) -> None:
    log = control_dir(root) / "tool_log" / f"{spec.name}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    with log.open("a") as f:
        f.write(f"{LOG_HEADER} {stamp} {' '.join(argv)}\n{text}\n")


def leak_hits(spec: ControlSpec, log_text: str, units: Iterable[str] | None = None,
              exclude: frozenset[str] = frozenset()) -> dict[str, list[str]]:  # fmt: skip
    """Per unit (all, or `units`), its true texts other than `exclude` that occur in the log,
    matched as the masker matches (case-, whitespace- and quote-insensitive, whole words);
    empty = no leak."""
    units = spec.unit_texts if units is None else units
    return {uid: found for uid in units
            if (found := text_hits([t for t in spec.unit_texts[uid] if t not in exclude],
                                   log_text))}  # fmt: skip


def text_hits(true_texts: Iterable[str], text: str) -> list[str]:
    """The true texts that occur in `text`, matched as the masker matches."""
    return [t for t in true_texts if re.search(rf"{_BEFORE}{_pattern(t)}{_AFTER}", text, re.I)]
