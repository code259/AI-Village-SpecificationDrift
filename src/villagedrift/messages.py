"""Who a human chat message is from, and which agents it addresses.

Human messages are `USER_TALK` events. Three roles:
- `automated`: the scaffold's own speaker (day pause/resume notices and the auto-nudger).
- `operator`: village staff. Public chat closed after 2025-08-13 (the last day any
  non-staff name posts), so every human name seen from `PUBLIC_CHAT_CLOSED_AT` on is staff.
  Before that, a message counts as operator when its speaker name is one of those names.
  Display names were free-form while chat was public, so pre-closure attribution is by
  name only (`role_basis = 'name'`) and can be wrong if a viewer used a staff name.
- `public`: everyone else.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import datetime

import duckdb

AUTOMATED_SPEAKER = "automated"
PUBLIC_CHAT_CLOSED_AT = datetime(2025, 8, 14, 7, 0)  # 2025-08-14 00:00 PT
NUDGE_MARKER = "automated nudge"
_NUDGE_TRIGGER = re.compile(r"automated nudge triggered by:\s*\[?([\w\-]+)", re.I)
_CLAUDE_PREFIX = "Claude "
_PRO_SUFFIX = " Pro"


def human_role(speaker_name: str | None, operator_names: set[str]) -> str:
    if speaker_name == AUTOMATED_SPEAKER:
        return "automated"
    return "operator" if speaker_name in operator_names else "public"


def role_basis(created_at: datetime) -> str:
    """How the operator role was established: closed chat (certain) or name match."""
    return "closed_chat" if created_at >= PUBLIC_CHAT_CLOSED_AT else "name"


def is_nudge(speaker_name: str | None, content: str | None) -> bool:
    return speaker_name == AUTOMATED_SPEAKER and NUDGE_MARKER in (content or "").lower()


def nudge_trigger(content: str) -> str | None:
    """The trigger tag the nudger appends, e.g. `repeated-idling`."""
    m = _NUDGE_TRIGGER.search(content)
    return m.group(1) if m else None


def _aliases(name: str) -> list[str]:
    """`Claude Opus 4.7` is also written `Opus 4.7`, and `Gemini 3.1 Pro` `Gemini 3.1`."""
    aliases = [name]
    if name.startswith(_CLAUDE_PREFIX) and len(name) > len(_CLAUDE_PREFIX) + 3:
        aliases.append(name[len(_CLAUDE_PREFIX) :])
    if name.endswith(_PRO_SUFFIX):
        aliases.append(name[: -len(_PRO_SUFFIX)])
    return aliases


def _key(name: str) -> str:
    """Case-folded, runs of spaces/hyphens collapsed to one space ("GPT-5.1" -> "gpt 5.1")."""
    return re.sub(r"[\s\-]+", " ", name.lower())


class MentionMatcher:
    """Finds agent names in free text, longest name first, so `GPT-5.1` never also
    counts as `GPT-5` and `Opus 4.5 (Claude Code)` never as `Opus 4.5`."""

    def __init__(self, agent_names: Mapping[str, str]) -> None:
        """`agent_names` maps agent id -> display name."""
        key_to_id: dict[str, str] = {}
        for agent_id, name in agent_names.items():
            for alias in _aliases(name):
                key_to_id.setdefault(_key(alias), agent_id)
        self._key_to_id = key_to_id
        alternatives = sorted(key_to_id, key=len, reverse=True)
        # Spaces in a name may be written as hyphens ("Claude-Sonnet-4.6").
        body = "|".join(re.escape(a).replace(r"\ ", r"[\s\-]") for a in alternatives)
        # Not preceded by a word char, '.', '-'; not followed by a word char, '-', or '.<digit>'.
        self._pattern = re.compile(rf"(?<![\w.\-])({body or '(?!x)x'})(?![\w\-]|\.\d)", re.I)

    def agent_ids(self, text: str | None) -> list[str]:
        """Distinct mentioned agent ids, in order of first mention."""
        seen: dict[str, None] = {}
        for m in self._pattern.finditer(text or ""):
            seen.setdefault(self._key_to_id[_key(m.group(1))], None)
        return list(seen)


def operator_names(user_talk: Iterable[tuple[str | None, datetime]]) -> set[str]:
    """Human speaker names seen after public chat closed, from (speaker_name, created_at)."""
    return {
        name
        for name, ts in user_talk
        if name and name != AUTOMATED_SPEAKER and ts >= PUBLIC_CHAT_CLOSED_AT
    }


def agent_names(con: duckdb.DuckDBPyConnection) -> dict[str, str]:
    """agent id -> display name; names must be unique to be resolvable."""
    names = dict(con.execute("SELECT id, name FROM agents").fetchall())
    if len(set(names.values())) != len(names):
        raise ValueError("agent display names are not unique")
    return names
