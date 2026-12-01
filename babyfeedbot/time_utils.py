"""Timezone helpers (UTC/GMT default, configurable via TIMEZONE) and manual parser."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from babyfeedbot.config import TIMEZONE_NAME

def _resolve_local_tz() -> tzinfo:
    """Resolve timezone: explicit TIMEZONE env -> system/router TZ -> UTC/GMT fallback."""
    if TIMEZONE_NAME:
        if TIMEZONE_NAME.upper() in ("UTC", "GMT"):
            return timezone.utc
        try:
            return ZoneInfo(TIMEZONE_NAME)
        except ZoneInfoNotFoundError:
            pass
    sys_tz = datetime.now().astimezone().tzinfo
    return sys_tz if sys_tz is not None else timezone.utc


LOCAL_TZ: tzinfo = _resolve_local_tz()

_RELATIVE_RE = re.compile(
    r"^-\s*(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?$",
    re.IGNORECASE,
)


def now_local() -> datetime:
    """Return current timezone-aware datetime in configured TIMEZONE (default UTC)."""
    return datetime.now(LOCAL_TZ)


def tz_label(dt: datetime | None = None) -> str:
    """Return short timezone label such as 'GMT' or 'EST'."""
    ref = (dt or now_local()).astimezone(LOCAL_TZ)
    name = ref.tzname() or "GMT"
    return "GMT" if name == "UTC" else name


def format_local(dt: datetime) -> str:
    """Format a datetime in configured timezone, e.g. '7:15 PM GMT'."""
    local_dt = dt.astimezone(LOCAL_TZ)
    return f"{local_dt.strftime('%I:%M %p').lstrip('0')} {tz_label(local_dt)}"


def format_ago(dt: datetime, reference: datetime | None = None) -> str:
    """Return a concise relative string like '2h 15m ago' or 'just now'."""
    ref = (reference or now_local()).astimezone(LOCAL_TZ)
    total_mins = int((ref - dt.astimezone(LOCAL_TZ)).total_seconds() // 60)
    if total_mins <= 0:
        return "just now"
    hours, mins = divmod(total_mins, 60)
    if hours >= 24:
        days, rem_h = divmod(hours, 24)
        return f"{days}d {rem_h}h ago" if rem_h else f"{days}d ago"
    if hours and mins:
        return f"{hours}h {mins}m ago"
    if hours:
        return f"{hours}h ago"
    return f"{mins}m ago"


def parse_manual_time(raw: str, reference: datetime | None = None) -> datetime:
    """Parse a user-supplied time string into a configured-timezone datetime.

    Supported formats:
      - Relative: '-15m', '-1h', '-1h30m'
      - 24-hour: '18:30', '7:05'
      - 12-hour: '6:30 PM', '6:30pm', '6 PM'
      - Full datetime: '2026-11-30 18:30', '2026-11-30 6:30 PM'
    """
    text = raw.strip()
    if not text:
        raise ValueError("Time cannot be empty.")

    ref = (reference or now_local()).astimezone(LOCAL_TZ)

    rel_match = _RELATIVE_RE.match(text)
    if rel_match and (rel_match.group(1) or rel_match.group(2)):
        hours = int(rel_match.group(1) or 0)
        minutes = int(rel_match.group(2) or 0)
        if hours == 0 and minutes == 0:
            raise ValueError("Relative offset must be greater than zero.")
        return ref - timedelta(hours=hours, minutes=minutes)

    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %I:%M %p", "%Y-%m-%d %I:%M%p"):
        try:
            parsed = datetime.strptime(text.upper(), fmt)
            return parsed.replace(tzinfo=LOCAL_TZ)
        except ValueError:
            pass

    for fmt in ("%H:%M", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"):
        try:
            parsed_time = datetime.strptime(text.upper(), fmt).time()
            candidate = datetime.combine(ref.date(), parsed_time, tzinfo=LOCAL_TZ)
            if candidate - ref > timedelta(hours=2):
                candidate -= timedelta(days=1)
            return candidate
        except ValueError:
            pass

    raise ValueError(
        "Could not understand time. Try e.g. '18:30', '6:30 PM', or '-15m'."
    )


def to_utc_iso(dt: datetime) -> str:
    """Return ISO-8601 UTC string."""
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def to_local_iso(dt: datetime) -> str:
    """Return ISO-8601 configured-timezone string."""
    return dt.astimezone(LOCAL_TZ).isoformat(timespec="seconds")
