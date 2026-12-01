"""Text formatting helpers for summaries and confirmations."""

from __future__ import annotations

from datetime import datetime

from babyfeedbot.config import EVENT_LABELS
from babyfeedbot.db import BabyTrackerDB, EventRecord
from babyfeedbot.time_utils import format_ago, format_local, now_local, tz_label


def md_escape(text: str) -> str:
    """Escape Telegram legacy Markdown special characters in dynamic text."""
    for ch in ("_", "*", "`", "["):
        text = text.replace(ch, f"\\{ch}")
    return text


def format_amount(amount_ml: float) -> str:
    return f"{int(amount_ml)} mL" if float(amount_ml).is_integer() else f"{amount_ml:g} mL"


def format_minutes(mins: float) -> str:
    return f"{int(mins)} min" if float(mins).is_integer() else f"{mins:g} min"


def format_weight(grams: float) -> str:
    return f"{int(grams)} g" if float(grams).is_integer() else f"{grams:g} g"


def format_duration(delta_seconds: float) -> str:
    total_mins = max(0, int(delta_seconds // 60))
    hours, mins = divmod(total_mins, 60)
    if hours and mins:
        return f"{hours}h {mins}m"
    if hours:
        return f"{hours}h"
    return f"{mins}m"


def format_event_label(
    event_type: str,
    *,
    feed_source: str | None = None,
    amount_ml: float | None = None,
    duration_min: float | None = None,
    weight_g: float | None = None,
    med_name: str | None = None,
    med_dose: str | None = None,
) -> str:
    """Format a concise event label with source/amount/duration/weight/med."""
    if event_type == "feed":
        if feed_source == "breast_milk":
            base = "🤱 Breast milk"
        elif feed_source == "formula":
            base = "🍼 Formula"
        else:
            base = "🍼 Feed"
    else:
        base = EVENT_LABELS.get(event_type, event_type)

    parts = [base]
    if med_name:
        parts.append(f"*{md_escape(med_name)}*")
    if med_dose:
        parts.append(f"({md_escape(med_dose)})")
    if amount_ml is not None:
        parts.append(f"*{format_amount(amount_ml)}*")
    elif duration_min is not None:
        parts.append(f"*{format_minutes(duration_min)}*")
    if weight_g is not None:
        parts.append(f"(*{format_weight(weight_g)}*)")
    return " ".join(parts)


def format_record_detail(rec: EventRecord) -> str:
    return format_event_label(
        rec.event_type,
        feed_source=rec.feed_source,
        amount_ml=rec.amount_ml,
        duration_min=rec.duration_min,
        weight_g=rec.weight_g,
        med_name=rec.med_name,
        med_dose=rec.med_dose,
    )


def format_today_text(db: BabyTrackerDB, chat_id: int) -> str:
    summary = db.get_today_summary(chat_id)
    now = now_local()

    feed_parts = [f"*{summary['feed_count']}* ({format_amount(summary['feed_total_ml'])})"]
    if summary["nursing_count"]:
        feed_parts.append(
            f"+ *{summary['nursing_count']}* nursing ({format_minutes(summary['nursing_total_min'])})"
        )

    sleep_total_str = (
        f" ({format_duration(summary['sleep_total_seconds'])} total)"
        if summary["sleep_total_seconds"] > 0
        else ""
    )

    lines = [
        f"📊 *Summary for {summary['date_str']} ({tz_label(now)})*",
        f"• 🍼 Feeds: {' '.join(feed_parts)}",
        f"• 🧷 Diapers: *{summary['diaper_count']}* | 💩 Poops: *{summary['poop_count']}*",
        f"• 😴 Sleeps: *{summary['sleep_count']}* | ☀️ Wakes: *{summary['wake_count']}*{sleep_total_str}",
        f"• 💊 Meds: *{summary['meds_count']}*",
    ]

    latest = summary["latest"]
    if latest:
        lines.append("\n*Latest (time since):*")
        for etype in ("feed", "diaper", "sleep", "wake", "poop", "meds"):
            rec = latest.get(etype)
            if not rec:
                continue
            dt = datetime.fromisoformat(rec.event_time_est)
            dt_str = format_local(dt)
            ago_str = format_ago(dt, now)
            label_str = format_record_detail(rec)
            comment_str = f" 💬 _{md_escape(rec.comment)}_" if rec.comment else ""
            lines.append(
                f"• {label_str}: *{ago_str}* ({dt_str}, {md_escape(rec.user_name)}){comment_str}"
            )
    return "\n".join(lines)


def format_week_text(db: BabyTrackerDB, chat_id: int) -> str:
    days = db.get_week_summary(chat_id, days=7)
    lines = [f"📈 *Last 7 Days ({tz_label()})*"]
    for d in days:
        ml_str = format_amount(d["feed_total_ml"])
        sleep_str = f"{d['sleep_hours']:g}h"
        lines.append(
            f"• *{d['date_label']}*: 🍼 {ml_str} | 😴 {sleep_str} | "
            f"🧷 {d['diaper_count']} | 💩 {d['poop_count']} | 💊 {d['meds_count']}"
        )
    return "\n".join(lines)
