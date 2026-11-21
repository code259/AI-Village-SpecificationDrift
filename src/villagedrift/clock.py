"""Village clock: UTC timestamps (naive) <-> Pacific-time calendar days."""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

PT = ZoneInfo("America/Los_Angeles")


def day_pt(ts: datetime | None) -> date | None:
    """Pacific-time calendar date of a naive UTC datetime (DST-aware)."""
    if ts is None:
        return None
    return ts.replace(tzinfo=UTC).astimezone(PT).date()


def day_start_utc(day: date) -> datetime:
    """Naive UTC instant of PT midnight starting `day`."""
    return datetime.combine(day, time(), tzinfo=PT).astimezone(UTC).replace(tzinfo=None)
