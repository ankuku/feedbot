"""Inline keyboard builders for the Telegram floater menus."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from babyfeedbot.config import (
    EVENT_LABELS,
    FEED_DURATION_PRESETS_MIN,
    FEED_PRESETS_ML,
    MED_DOSE_PRESETS,
    MED_PRESETS,
)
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
                {"text": "💊 Meds", "callback_data": "act:meds"},
            ],
            [
                {"text": "📊 Today", "callback_data": "act:today"},
                {"text": "⚙️ More", "callback_data": "act:more"},
            ],
        ]
    }


def feed_source_keyboard() -> dict[str, Any]:
    return {
        "inline_keyboard": [
            [
                {"text": "🍼 Formula", "callback_data": "feed_src:formula"},
                {"text": "🤱 Breast milk", "callback_data": "feed_src:breast_milk"},
            ],
            [
                {"text": "⬅️ Back", "callback_data": "nav:menu"},
                {"text": "❌ Cancel", "callback_data": "nav:cancel"},
            ],
        ]
    }


def breast_milk_mode_keyboard() -> dict[str, Any]:
    return {
        "inline_keyboard": [
            [
                {"text": "🍼 Amount (mL)", "callback_data": "bm_mode:amount"},
                {"text": "⏱️ Duration (min)", "callback_data": "bm_mode:duration"},
            ],
            [
                {"text": "⬅️ Back", "callback_data": "act:feed"},
                {"text": "❌ Cancel", "callback_data": "nav:cancel"},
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


def feed_duration_keyboard() -> dict[str, Any]:
    rows = [
        [
            {"text": f"{FEED_DURATION_PRESETS_MIN[0]} min", "callback_data": f"feed_dur:{FEED_DURATION_PRESETS_MIN[0]}"},
            {"text": f"{FEED_DURATION_PRESETS_MIN[1]} min", "callback_data": f"feed_dur:{FEED_DURATION_PRESETS_MIN[1]}"},
        ],
        [
            {"text": f"{FEED_DURATION_PRESETS_MIN[2]} min", "callback_data": f"feed_dur:{FEED_DURATION_PRESETS_MIN[2]}"},
            {"text": f"{FEED_DURATION_PRESETS_MIN[3]} min", "callback_data": f"feed_dur:{FEED_DURATION_PRESETS_MIN[3]}"},
        ],
        [
            {"text": f"{FEED_DURATION_PRESETS_MIN[4]} min", "callback_data": f"feed_dur:{FEED_DURATION_PRESETS_MIN[4]}"},
            {"text": "✏️ Other (min)", "callback_data": "feed_dur:other"},
        ],
        [
            {"text": "⬅️ Back", "callback_data": "feed_src:breast_milk"},
            {"text": "❌ Cancel", "callback_data": "nav:cancel"},
        ],
    ]
    return {"inline_keyboard": rows}


def med_choice_keyboard() -> dict[str, Any]:
    """Choose a common infant med/supplement or enter a custom one."""
    return {
        "inline_keyboard": [
            [
                {"text": MED_PRESETS[0][1], "callback_data": f"med_pick:{MED_PRESETS[0][0]}"},
                {"text": MED_PRESETS[1][1], "callback_data": f"med_pick:{MED_PRESETS[1][0]}"},
            ],
            [
                {"text": MED_PRESETS[2][1], "callback_data": f"med_pick:{MED_PRESETS[2][0]}"},
                {"text": MED_PRESETS[3][1], "callback_data": f"med_pick:{MED_PRESETS[3][0]}"},
            ],
            [
                {"text": MED_PRESETS[4][1], "callback_data": f"med_pick:{MED_PRESETS[4][0]}"},
                {"text": "✏️ Other", "callback_data": "med_pick:other"},
            ],
            [
                {"text": "⬅️ Back", "callback_data": "nav:menu"},
                {"text": "❌ Cancel", "callback_data": "nav:cancel"},
            ],
        ]
    }


def med_dose_keyboard(med_name: str) -> dict[str, Any]:
    """Choose a standard dose for the selected med, Other dose, or Skip."""
    presets = MED_DOSE_PRESETS.get(med_name, MED_DOSE_PRESETS["default"])
    rows = []
    for i in range(0, len(presets), 2):
        row = [{"text": presets[i], "callback_data": f"med_dose:{presets[i]}"}]
        if i + 1 < len(presets):
            row.append(
                {"text": presets[i + 1], "callback_data": f"med_dose:{presets[i + 1]}"}
            )
        rows.append(row)
    rows.append(
        [
            {"text": "✏️ Other dose", "callback_data": "med_dose:other"},
            {"text": "⏭️ Skip", "callback_data": "med_dose:skip"},
        ]
    )
    rows.append(
        [
            {"text": "⬅️ Back", "callback_data": "act:meds"},
            {"text": "❌ Cancel", "callback_data": "nav:cancel"},
        ]
    )
    return {"inline_keyboard": rows}


def time_choice_keyboard(back_cb: str = "nav:menu") -> dict[str, Any]:
    return {
        "inline_keyboard": [
            [
                {"text": "🕒 Now", "callback_data": "time:now"},
                {"text": "⌨️ Other", "callback_data": "time:other"},
            ],
            [
                {"text": "⬅️ Back", "callback_data": back_cb},
                {"text": "❌ Cancel", "callback_data": "nav:cancel"},
            ],
        ]
    }


def other_time_keyboard() -> dict[str, Any]:
    """Quick relative-time buttons + Type exact time option."""
    return {
        "inline_keyboard": [
            [
                {"text": "-5m", "callback_data": "time:ago5"},
                {"text": "-10m", "callback_data": "time:ago10"},
            ],
            [
                {"text": "-15m", "callback_data": "time:ago15"},
                {"text": "-30m", "callback_data": "time:ago30"},
            ],
            [
                {"text": "-1h", "callback_data": "time:ago60"},
                {"text": "⌨️ Type time", "callback_data": "time:type"},
            ],
            [
                {"text": "⬅️ Back", "callback_data": "time:back"},
                {"text": "❌ Cancel", "callback_data": "nav:cancel"},
            ],
        ]
    }


def optional_step_keyboard(include_weight: bool = False) -> dict[str, Any]:
    """Post-time optional step for comments (and diaper weight)."""
    rows = [
        [
            {"text": "⏭️ Skip", "callback_data": "opt:skip"},
            {"text": "✏️ Add comment", "callback_data": "opt:comment"},
        ]
    ]
    if include_weight:
        rows.append(
            [
                {"text": "⚖️ Weight (g)", "callback_data": "opt:weight"},
                {"text": "❌ Cancel", "callback_data": "nav:cancel"},
            ]
        )
    else:
        rows.append(
            [
                {"text": "⬅️ Back", "callback_data": "opt:back"},
                {"text": "❌ Cancel", "callback_data": "nav:cancel"},
            ]
        )
    return {"inline_keyboard": rows}


def more_keyboard() -> dict[str, Any]:
    """Secondary menu for charts, weekly summary, exports, backups, undo, and delete."""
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
                {"text": "↩️ Undo Last", "callback_data": "more:undo"},
                {"text": "🗑️ Delete Entry", "callback_data": "more:del_list"},
            ],
            [
                {"text": "⬅️ Back", "callback_data": "nav:menu"},
                {"text": "❌ Cancel", "callback_data": "nav:cancel"},
            ],
        ]
    }


def chart_metric_keyboard() -> dict[str, Any]:
    """Choose which metric to chart."""
    return {
        "inline_keyboard": [
            [
                {"text": "🍼 Feed (mL)", "callback_data": "chart_m:feed"},
                {"text": "😴 Sleep (hrs)", "callback_data": "chart_m:sleep"},
            ],
            [
                {"text": "🧷 Diapers", "callback_data": "chart_m:diaper"},
                {"text": "💩 Poops", "callback_data": "chart_m:poop"},
            ],
            [
                {"text": "💊 Meds", "callback_data": "chart_m:meds"},
                {"text": "⬅️ Back", "callback_data": "act:more"},
            ],
        ]
    }


def chart_range_keyboard(metric: str) -> dict[str, Any]:
    """Chart range selection menu for a chosen metric."""
    return {
        "inline_keyboard": [
            [
                {"text": "📊 7 Days (PNG)", "callback_data": f"chart_r:{metric}:7"},
                {"text": "📊 14 Days (PNG)", "callback_data": f"chart_r:{metric}:14"},
            ],
            [
                {"text": "📊 30 Days (PNG)", "callback_data": f"chart_r:{metric}:30"},
                {"text": "📉 7 Days (Text)", "callback_data": f"chart_r:{metric}:u7"},
            ],
            [
                {"text": "⬅️ Back", "callback_data": "more:charts"},
                {"text": "❌ Cancel", "callback_data": "nav:cancel"},
            ],
        ]
    }


def delete_list_keyboard(events: list[EventRecord]) -> dict[str, Any]:
    """List recent entries so caregivers can delete any specific mistake."""
    rows = []
    for rec in events:
        dt_str = format_local(datetime.fromisoformat(rec.event_time_est)).rsplit(" ", 1)[0]
        detail = ""
        if rec.amount_ml is not None:
            detail = f" {int(rec.amount_ml) if float(rec.amount_ml).is_integer() else rec.amount_ml:g}mL"
        elif rec.duration_min is not None:
            detail = f" {int(rec.duration_min) if float(rec.duration_min).is_integer() else rec.duration_min:g}m"
        elif rec.weight_g is not None:
            detail = f" {int(rec.weight_g) if float(rec.weight_g).is_integer() else rec.weight_g:g}g"
        elif rec.med_name:
            dose_part = f" {rec.med_dose}" if rec.med_dose else ""
            detail = f" ({rec.med_name}{dose_part})"
        label = EVENT_LABELS.get(rec.event_type, rec.event_type)
        btn_text = f"❌ {label}{detail} · {dt_str} ({rec.user_name})"
        rows.append([{"text": btn_text, "callback_data": f"del:{rec.id}"}])

    rows.append(
        [
            {"text": "⬅️ Back", "callback_data": "act:more"},
            {"text": "❌ Cancel", "callback_data": "nav:cancel"},
        ]
    )
    return {"inline_keyboard": rows}
