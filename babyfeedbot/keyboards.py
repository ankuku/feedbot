"""Inline keyboard builders for the Telegram floater menus."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from babyfeedbot.config import EVENT_LABELS, FEED_PRESETS_ML
from babyfeedbot.db import EventRecord
from babyfeedbot.time_utils import format_local


def main_floater_keyboard() -> dict[str, Any]:
    return {
        "inline_keyboard": [
            [
                {"text": "🍼 Feed", "callback_data": "act:feed"},
                {"text": "🧷 Diaper", "callback_data": "act:diaper"},
            ],
            [
                {"text": "😴 Sleep", "callback_data": "act:sleep"},
                {"text": "☀️ Wake up", "callback_data": "act:wake"},
            ],
            [
                {"text": "💩 Poop", "callback_data": "act:poop"},
                {"text": "📊 Today", "callback_data": "act:today"},
            ],
            [
                {"text": "↩️ Undo", "callback_data": "act:undo"},
                {"text": "⚙️ More", "callback_data": "act:more"},
            ],
        ]
    }


def feed_amount_keyboard() -> dict[str, Any]:
    rows = []
    for i in range(0, len(FEED_PRESETS_ML), 2):
        left = FEED_PRESETS_ML[i]
        right = FEED_PRESETS_ML[i + 1]
        rows.append(
            [
                {"text": f"{left} mL", "callback_data": f"feed_amt:{left}"},
                {"text": f"{right} mL", "callback_data": f"feed_amt:{right}"},
            ]
        )
    rows.append(
        [
            {"text": "✏️ Other (mL)", "callback_data": "feed_amt:other"},
            {"text": "❌ Cancel", "callback_data": "nav:cancel"},
        ]
    )
    return {"inline_keyboard": rows}


def _amt_suffix(amount_ml: Optional[float]) -> str:
    if amount_ml is None:
        return ""
    return f":{int(amount_ml) if float(amount_ml).is_integer() else amount_ml}"


def time_choice_keyboard(
    event_type: str, amount_ml: Optional[float] = None
) -> dict[str, Any]:
    amt_part = _amt_suffix(amount_ml)
    back_cb = "act:feed" if event_type == "feed" else "nav:menu"
    return {
        "inline_keyboard": [
            [
                {"text": "🕒 Now", "callback_data": f"time:now:{event_type}{amt_part}"},
                {"text": "⌨️ Manual", "callback_data": f"time:manual:{event_type}{amt_part}"},
            ],
            [
                {"text": "⬅️ Back", "callback_data": back_cb},
                {"text": "❌ Cancel", "callback_data": "nav:cancel"},
            ],
        ]
    }


def manual_time_keyboard(
    event_type: str, amount_ml: Optional[float] = None
) -> dict[str, Any]:
    """Quick relative-time buttons + Type exact time option."""
    amt_part = _amt_suffix(amount_ml)
    return {
        "inline_keyboard": [
            [
                {"text": "-5m", "callback_data": f"time:ago5:{event_type}{amt_part}"},
                {"text": "-10m", "callback_data": f"time:ago10:{event_type}{amt_part}"},
            ],
            [
                {"text": "-15m", "callback_data": f"time:ago15:{event_type}{amt_part}"},
                {"text": "-30m", "callback_data": f"time:ago30:{event_type}{amt_part}"},
            ],
            [
                {"text": "-1h", "callback_data": f"time:ago60:{event_type}{amt_part}"},
                {"text": "⌨️ Type time", "callback_data": f"time:type:{event_type}{amt_part}"},
            ],
            [
                {"text": "⬅️ Back", "callback_data": f"time:back:{event_type}{amt_part}"},
                {"text": "❌ Cancel", "callback_data": "nav:cancel"},
            ],
        ]
    }


def more_keyboard() -> dict[str, Any]:
    """Secondary menu for charts, weekly summary, exports, backups, and entry deletion."""
    return {
        "inline_keyboard": [
            [
                {"text": "📊 Charts", "callback_data": "more:charts"},
                {"text": "📈 7-Day Summary", "callback_data": "more:week"},
            ],
            [
                {"text": "📤 Export CSV", "callback_data": "more:csv"},
                {"text": "💾 Backup DB", "callback_data": "more:backup"},
            ],
            [
                {"text": "🗑️ Delete Entry", "callback_data": "more:del_list"},
                {"text": "⬅️ Back", "callback_data": "nav:menu"},
            ],
        ]
    }


def charts_keyboard() -> dict[str, Any]:
    """Chart range selection menu."""
    return {
        "inline_keyboard": [
            [
                {"text": "📊 7 Days (PNG)", "callback_data": "chart:7"},
                {"text": "📊 14 Days (PNG)", "callback_data": "chart:14"},
            ],
            [
                {"text": "📊 30 Days (PNG)", "callback_data": "chart:30"},
                {"text": "📉 7 Days (Text)", "callback_data": "chart:unicode7"},
            ],
            [
                {"text": "⬅️ Back", "callback_data": "act:more"},
                {"text": "❌ Cancel", "callback_data": "nav:cancel"},
            ],
        ]
    }


def delete_list_keyboard(events: list[EventRecord]) -> dict[str, Any]:
    """List recent entries so caregivers can delete any specific mistake."""
    rows = []
    for rec in events:
        dt_str = format_local(datetime.fromisoformat(rec.event_time_est)).rsplit(" ", 1)[0]
        amt = ""
        if rec.amount_ml is not None:
            amt = f" {int(rec.amount_ml) if float(rec.amount_ml).is_integer() else rec.amount_ml:g}mL"
        label = EVENT_LABELS.get(rec.event_type, rec.event_type)
        btn_text = f"❌ {label}{amt} · {dt_str} ({rec.user_name})"
        rows.append([{"text": btn_text, "callback_data": f"del:{rec.id}"}])

    rows.append(
        [
            {"text": "⬅️ Back", "callback_data": "act:more"},
            {"text": "❌ Cancel", "callback_data": "nav:cancel"},
        ]
    )
    return {"inline_keyboard": rows}
