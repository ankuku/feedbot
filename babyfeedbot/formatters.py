"""Text formatting helpers for summaries and confirmations."""

from __future__ import annotations

from datetime import datetime

from babyfeedbot.config import EVENT_LABELS
from babyfeedbot.db import BabyTrackerDB
from babyfeedbot.time_utils import format_ago, format_local, now_local, tz_label


def md_escape(text: str) -> str:
    """Escape Telegram legacy Markdown special characters in dynamic text."""
    for ch in ("_", "*", "`", "["):
        text = text.replace(ch, f"\\{ch}")
    return text


def format_amount(amount_ml: float) -> str:
    return f"{int(amount_ml)} mL" if float(amount_ml).is_integer() else f"{amount_ml:g} mL"


def format_duration(delta_seconds: float) -> str:
    total_mins = max(0, int(delta_seconds // 60))
    hours, mins = divmod(total_mins, 60)
    if hours and mins:
        return f"{hours}h {mins}m"
    if hours:
        return f"{hours}h"
    return f"{mins}m"


def format_today_text(db: BabyTrackerDB, chat_id: int) -> str:
    summary = db.get_today_summary(chat_id)
    now = now_local()
    lines = [
        f"📊 *Summary for {summary['date_str']} ({tz_label(now)})*",
        f"• 🍼 Feeds: *{summary['feed_count']}* ({format_amount(summary['feed_total_ml'])})",
        f"• 🧷 Diapers: *{summary['diaper_count']}*",
        f"• 💩 Poops: *{summary['poop_count']}*",
        f"• 😴 Sleeps: *{summary['sleep_count']}* | ☀️ Wakes: *{summary['wake_count']}*",
    ]

    latest = summary["latest"]
    if latest:
        lines.append("\n*Latest (time since):*")
        for etype in ("feed", "diaper", "sleep", "wake", "poop"):
            rec = latest.get(etype)
            if not rec:
                continue
            dt = datetime.fromisoformat(rec.event_time_est)
            dt_str = format_local(dt)
            ago_str = format_ago(dt, now)
            extra = f" ({format_amount(rec.amount_ml)})" if rec.amount_ml is not None else ""
            lines.append(
                f"• {EVENT_LABELS[etype]}{extra} — *{ago_str}* ({dt_str}, {md_escape(rec.user_name)})"
            )
    return "\n".join(lines)


def format_week_text(db: BabyTrackerDB, chat_id: int) -> str:
    days = db.get_week_summary(chat_id, days=7)
    lines = [f"📈 *Last 7 Days ({tz_label()})*"]
    for d in days:
        ml_str = format_amount(d["feed_total_ml"])
        lines.append(
            f"• *{d['date_label']}*: 🍼 {d['feed_count']} ({ml_str}) | "
            f"🧷 {d['diaper_count']} | 💩 {d['poop_count']} | 😴 {d['sleep_count']}"
        )
    return "\n".join(lines)
