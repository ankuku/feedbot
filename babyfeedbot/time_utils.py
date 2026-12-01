"""Eastern Time (US/Canada) helpers and manual time input parser."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class _USEasternFallback(tzinfo):
    """Pure-Python US/Canada Eastern Time fallback when tzdata is absent (e.g. OpenWrt)."""

    @staticmethod
    def _nth_sunday(year: int, month: int, n: int) -> datetime:
        first = datetime(year, month, 1)
        offset = (6 - first.weekday()) % 7
        return first + timedelta(days=offset + 7 * (n - 1))

    def _is_dst(self, dt: datetime) -> bool:
        year = dt.year
        # US DST: 2nd Sunday of March 02:00 -> 1st Sunday of November 02:00
        dst_start = self._nth_sunday(year, 3, 2).replace(hour=2)
        dst_end = self._nth_sunday(year, 11, 1).replace(hour=2)
        naive = dt.replace(tzinfo=None)
        return dst_start <= naive < dst_end

    def utcoffset(self, dt: datetime | None) -> timedelta:
        if dt is not None and self._is_dst(dt):
            return timedelta(hours=-4)
        return timedelta(hours=-5)

    def dst(self, dt: datetime | None) -> timedelta:
        if dt is not None and self._is_dst(dt):
            return timedelta(hours=1)
        return timedelta(0)

    def tzname(self, dt: datetime | None) -> str:
        if dt is not None and self._is_dst(dt):
            return "EDT"
        return "EST"


try:
    EST_TZ: tzinfo = ZoneInfo("America/New_York")
except ZoneInfoNotFoundError:
    EST_TZ = _USEasternFallback()

_RELATIVE_RE = re.compile(
    r"^-\s*(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?$",
    re.IGNORECASE,
)


def now_est() -> datetime:
    """Return current timezone-aware datetime in America/New_York."""
    return datetime.now(EST_TZ)


def format_est(dt: datetime) -> str:
    """Format a datetime in Eastern Time, e.g. '07:15 PM EST'."""
    local_dt = dt.astimezone(EST_TZ)
    return local_dt.strftime("%I:%M %p %Z").lstrip("0")


def format_ago(dt: datetime, reference: datetime | None = None) -> str:
    """Return a concise relative string like '2h 15m ago' or 'just now'."""
    ref = (reference or now_est()).astimezone(EST_TZ)
    total_mins = int((ref - dt.astimezone(EST_TZ)).total_seconds() // 60)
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
    """Parse a user-supplied time string into an America/New_York datetime.

    Supported formats:
      - Relative: '-15m', '-1h', '-1h30m'
      - 24-hour: '18:30', '7:05'
      - 12-hour: '6:30 PM', '6:30pm', '6 PM'
      - Full datetime: '2026-11-30 18:30', '2026-11-30 6:30 PM'
    """
    text = raw.strip()
    if not text:
        raise ValueError("Time cannot be empty.")

    ref = (reference or now_est()).astimezone(EST_TZ)

    # Relative offset like -15m, -1h, -1h30m
    rel_match = _RELATIVE_RE.match(text)
    if rel_match and (rel_match.group(1) or rel_match.group(2)):
        hours = int(rel_match.group(1) or 0)
        minutes = int(rel_match.group(2) or 0)
        if hours == 0 and minutes == 0:
            raise ValueError("Relative offset must be greater than zero.")
        return ref - timedelta(hours=hours, minutes=minutes)

    # Full date + time formats
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %I:%M %p", "%Y-%m-%d %I:%M%p"):
        try:
            parsed = datetime.strptime(text.upper(), fmt)
            return parsed.replace(tzinfo=EST_TZ)
        except ValueError:
            pass

    # Time-only formats (assume today in EST; if >2h in future, assume yesterday)
    time_formats = ("%H:%M", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p")
    for fmt in time_formats:
        try:
            parsed_time = datetime.strptime(text.upper(), fmt).time()
            candidate = datetime.combine(ref.date(), parsed_time, tzinfo=EST_TZ)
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


def to_est_iso(dt: datetime) -> str:
    """Return ISO-8601 America/New_York string."""
    return dt.astimezone(EST_TZ).isoformat(timespec="seconds")
