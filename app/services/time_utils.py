"""Time helpers.

All timestamps are stored in UTC (naive datetimes representing UTC, which
is what SQLite + SQLAlchemy give us by default). Rendering to a server
local timezone goes through `to_local()` so tests can freeze time and
assert on both the stored UTC value and the rendered local value.
"""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from flask import current_app


def utcnow() -> datetime:
    """Current UTC time as a naive datetime (matches how we store timestamps)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_local(dt: datetime | None) -> datetime | None:
    """Convert a stored (naive, UTC) datetime to the configured display timezone.

    Returns a naive datetime in local time, suitable for direct formatting
    in templates via strftime.
    """
    if dt is None:
        return None
    tz_name = current_app.config.get("DISPLAY_TIMEZONE", "UTC")
    aware_utc = dt.replace(tzinfo=timezone.utc)
    local = aware_utc.astimezone(ZoneInfo(tz_name))
    return local.replace(tzinfo=None)


def format_local(dt: datetime | None, fmt: str = "%d %b %Y %H:%M") -> str:
    local = to_local(dt)
    if local is None:
        return "—"
    return local.strftime(fmt)
