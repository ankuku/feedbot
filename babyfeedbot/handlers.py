"""Telegram update handlers (messages, inline callbacks, and group membership)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Optional

from babyfeedbot.charts import render_feed_chart_png, render_unicode_chart
from babyfeedbot.config import EVENT_LABELS, is_chat_allowed
from babyfeedbot.db import BabyTrackerDB
from babyfeedbot.formatters import (
    format_amount,
    format_duration,
    format_today_text,
    format_week_text,
    md_escape,
)
from babyfeedbot.keyboards import (
    charts_keyboard,
    delete_list_keyboard,
    feed_amount_keyboard,
    main_floater_keyboard,
    manual_time_keyboard,
    more_keyboard,
    time_choice_keyboard,
)
from babyfeedbot.tg_client import TelegramClient
from babyfeedbot.time_utils import format_local, now_local, parse_manual_time, tz_label


@dataclass
class PendingAction:
    """Tracks a user's in-progress manual input and temporary messages."""

    step: str  # "awaiting_feed_amount" | "awaiting_manual_time"
    event_type: str
    amount_ml: Optional[float] = None
    floater_msg_id: Optional[int] = None
    temp_msg_ids: list[int] = field(default_factory=list)


PENDING_INPUTS: dict[tuple[int, int], PendingAction] = {}
LAST_FLOATER_MSG_ID: dict[int, int] = {}


def _user_display_name(user: Optional[dict[str, Any]]) -> str:
    if not user:
        return "Caregiver"
    return user.get("first_name") or user.get("username") or "Caregiver"


def _post_fresh_floater(
    bot: TelegramClient,
    chat_id: int,
    text: str = "👶 *Baby Tracker* — tap an option:",
    reply_markup: Optional[dict[str, Any]] = None,
) -> int:
    """Delete previous floater (if any) and post one clean floater at the bottom."""
    prev_id = LAST_FLOATER_MSG_ID.pop(chat_id, None)
    bot.delete_message_safe(chat_id, prev_id)
    sent = bot.send_message(
        chat_id,
        text,
        parse_mode="Markdown",
        reply_markup=reply_markup or main_floater_keyboard(),
    )
    msg_id = sent["message_id"]
    LAST_FLOATER_MSG_ID[chat_id] = msg_id
    return msg_id


def _cleanup_pending(bot: TelegramClient, chat_id: int, user_id: int) -> None:
    pending = PENDING_INPUTS.pop((chat_id, user_id), None)
    if not pending:
        return
    for mid in pending.temp_msg_ids:
        bot.delete_message_safe(chat_id, mid)


def _commit_and_confirm(
    bot: TelegramClient,
    db: BabyTrackerDB,
    *,
    chat_id: int,
    user_id: int,
    user_name: str,
    event_type: str,
    event_time: datetime,
    amount_ml: Optional[float],
    source_floater_id: Optional[int] = None,
) -> None:
    """Log event, clean temporary messages, post 1-line summary + 1 fresh floater."""
    _cleanup_pending(bot, chat_id, user_id)
    if source_floater_id is not None:
        bot.delete_message_safe(chat_id, source_floater_id)
        if LAST_FLOATER_MSG_ID.get(chat_id) == source_floater_id:
            LAST_FLOATER_MSG_ID.pop(chat_id, None)

    duration_note = ""
    if event_type == "wake":
        last_sleep = db.get_last_sleep_before(chat_id, event_time)
        if last_sleep and event_time > last_sleep:
            dur = format_duration((event_time - last_sleep).total_seconds())
            duration_note = f" (slept {dur})"

    db.log_event(
        chat_id=chat_id,
        user_id=user_id,
        user_name=user_name,
        event_type=event_type,
        event_time=event_time,
        amount_ml=amount_ml,
    )

    label = EVENT_LABELS[event_type]
    amt_str = f" *{format_amount(amount_ml)}*" if amount_ml is not None else ""
    time_str = format_local(event_time)

    bot.send_message(
        chat_id,
        f"✅ {label}{amt_str} — *{time_str}*{duration_note} (_{md_escape(user_name)}_)",
        parse_mode="Markdown",
    )
    _post_fresh_floater(bot, chat_id)


def _handle_undo(bot: TelegramClient, db: BabyTrackerDB, chat_id: int) -> None:
    removed = db.undo_last_event(chat_id)
    if not removed:
        _post_fresh_floater(bot, chat_id, "Nothing to undo yet.")
        return
    dt_str = format_local(datetime.fromisoformat(removed.event_time_est))
    amt_str = f" ({format_amount(removed.amount_ml)})" if removed.amount_ml is not None else ""
    bot.send_message(
        chat_id,
        f"↩️ Removed: {EVENT_LABELS[removed.event_type]}{amt_str} at {dt_str}",
    )
    _post_fresh_floater(bot, chat_id)


def handle_message(bot: TelegramClient, db: BabyTrackerDB, msg: dict[str, Any]) -> None:
    chat = msg.get("chat") or {}
    chat_id = chat.get("id")
    if chat_id is None:
        return

    text = (msg.get("text") or "").strip()
    if text and text.split()[0].split("@")[0].lower() == "/chatid":
        bot.send_message(chat_id, f"Chat ID: `{chat_id}`", parse_mode="Markdown")
        return

    if not is_chat_allowed(chat_id):
        return

    if msg.get("new_chat_members"):
        _post_fresh_floater(
            bot,
            chat_id,
            "👋 Welcome! *Baby Tracker* is ready — tap an option below:",
        )
        return

    if not text:
        return

    msg_id = msg.get("message_id")
    user = msg.get("from") or {}
    user_id = user.get("id", 0)
    user_name = _user_display_name(user)

    if text.startswith("/"):
        cmd = text.split()[0].split("@")[0].lower()
        bot.delete_message_safe(chat_id, msg_id)
        if cmd in ("/start", "/menu"):
            _post_fresh_floater(bot, chat_id)
        elif cmd == "/feed":
            _post_fresh_floater(
                bot, chat_id, "🍼 *Feed* — choose amount (mL):", feed_amount_keyboard()
            )
        elif cmd in ("/diaper", "/sleep", "/wake", "/poop"):
            etype = cmd[1:]
            _post_fresh_floater(
                bot,
                chat_id,
                f"{EVENT_LABELS[etype]} — choose time ({tz_label()}):",
                time_choice_keyboard(etype),
            )
        elif cmd == "/today":
            _post_fresh_floater(bot, chat_id, format_today_text(db, chat_id))
        elif cmd == "/week":
            _post_fresh_floater(bot, chat_id, format_week_text(db, chat_id), more_keyboard())
        elif cmd == "/chart":
            _post_fresh_floater(bot, chat_id, "📊 *Feed Charts* — choose range:", charts_keyboard())
        elif cmd == "/undo":
            _handle_undo(bot, db, chat_id)
        return

    pending = PENDING_INPUTS.get((chat_id, user_id))
    if not pending:
        return

    if msg_id is not None:
        pending.temp_msg_ids.append(msg_id)

    if pending.step == "awaiting_feed_amount":
        cleaned = text.lower().replace("ml", "").strip()
        try:
            amount_ml = float(cleaned)
            if amount_ml <= 0 or amount_ml > 2000:
                raise ValueError
        except ValueError:
            warn = bot.send_message(
                chat_id, "⚠️ Enter a valid number in mL (e.g. `95`):", parse_mode="Markdown"
            )
            pending.temp_msg_ids.append(warn["message_id"])
            return

        floater_id = pending.floater_msg_id
        _cleanup_pending(bot, chat_id, user_id)
        prompt_text = f"🍼 *Feed ({format_amount(amount_ml)})* — choose time ({tz_label()}):"
        kb = time_choice_keyboard("feed", amount_ml)
        if floater_id is not None:
            bot.edit_message_text(chat_id, floater_id, prompt_text, parse_mode="Markdown", reply_markup=kb)
        else:
            _post_fresh_floater(bot, chat_id, prompt_text, kb)
        return

    if pending.step == "awaiting_manual_time":
        try:
            event_time = parse_manual_time(text)
        except ValueError as exc:
            warn = bot.send_message(chat_id, f"⚠️ {exc}")
            pending.temp_msg_ids.append(warn["message_id"])
            return

        _commit_and_confirm(
            bot,
            db,
            chat_id=chat_id,
            user_id=user_id,
            user_name=user_name,
            event_type=pending.event_type,
            event_time=event_time,
            amount_ml=pending.amount_ml,
            source_floater_id=pending.floater_msg_id,
        )


def handle_callback(bot: TelegramClient, db: BabyTrackerDB, query: dict[str, Any]) -> None:
    qid = query.get("id")
    if qid:
        bot.answer_callback_query(qid)

    msg = query.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    message_id = msg.get("message_id")
    user = query.get("from") or {}
    user_id = user.get("id", 0)
    user_name = _user_display_name(user)
    data = query.get("data") or ""

    if chat_id is None or message_id is None or not is_chat_allowed(chat_id):
        return

    LAST_FLOATER_MSG_ID[chat_id] = message_id

    if data in ("nav:menu", "nav:cancel"):
        _cleanup_pending(bot, chat_id, user_id)
        bot.edit_message_text(
            chat_id,
            message_id,
            "👶 *Baby Tracker* — tap an option:",
            parse_mode="Markdown",
            reply_markup=main_floater_keyboard(),
        )
        return

    if data.startswith("act:"):
        action = data.split(":", 1)[1]
        if action == "feed":
            bot.edit_message_text(
                chat_id,
                message_id,
                "🍼 *Feed* — choose amount (mL):",
                parse_mode="Markdown",
                reply_markup=feed_amount_keyboard(),
            )
        elif action == "today":
            bot.edit_message_text(
                chat_id,
                message_id,
                format_today_text(db, chat_id),
                parse_mode="Markdown",
                reply_markup=main_floater_keyboard(),
            )
        elif action == "undo":
            _handle_undo(bot, db, chat_id)
        elif action == "more":
            bot.edit_message_text(
                chat_id,
                message_id,
                "⚙️ *More Options*:",
                parse_mode="Markdown",
                reply_markup=more_keyboard(),
            )
        elif action in ("diaper", "sleep", "wake", "poop"):
            bot.edit_message_text(
                chat_id,
                message_id,
                f"{EVENT_LABELS[action]} — choose time ({tz_label()}):",
                reply_markup=time_choice_keyboard(action),
            )
        return

    if data.startswith("more:"):
        sub = data.split(":", 1)[1]
        if sub == "charts":
            bot.edit_message_text(
                chat_id,
                message_id,
                "📊 *Feed Charts* — choose range:",
                parse_mode="Markdown",
                reply_markup=charts_keyboard(),
            )
        elif sub == "week":
            bot.edit_message_text(
                chat_id,
                message_id,
                format_week_text(db, chat_id),
                parse_mode="Markdown",
                reply_markup=more_keyboard(),
            )
        elif sub == "csv":
            csv_bytes = db.export_csv_bytes(chat_id)
            fname = f"baby_log_{now_local().strftime('%Y%m%d')}.csv"
            bot.send_document(chat_id, fname, csv_bytes, caption="📤 Baby Tracker CSV export")
            _post_fresh_floater(bot, chat_id)
        elif sub == "backup":
            db_bytes = db.db_path.read_bytes()
            fname = f"baby_tracker_{now_local().strftime('%Y%m%d')}.db"
            bot.send_document(chat_id, fname, db_bytes, caption="💾 SQLite database backup")
            _post_fresh_floater(bot, chat_id)
        elif sub == "del_list":
            events = db.get_recent_events(chat_id, limit=8)
            if not events:
                bot.edit_message_text(
                    chat_id,
                    message_id,
                    "No entries to delete yet.",
                    reply_markup=more_keyboard(),
                )
            else:
                bot.edit_message_text(
                    chat_id,
                    message_id,
                    "🗑️ *Tap an entry to delete it:*",
                    parse_mode="Markdown",
                    reply_markup=delete_list_keyboard(events),
                )
        return

    if data.startswith("chart:"):
        choice = data.split(":", 1)[1]
        if choice == "unicode7":
            days_data = db.get_week_summary(chat_id, days=7)
            text_chart = f"📉 *7-Day Feed Chart ({tz_label()})*\n{render_unicode_chart(days_data)}"
            bot.edit_message_text(
                chat_id,
                message_id,
                text_chart,
                parse_mode="Markdown",
                reply_markup=charts_keyboard(),
            )
            return

        days_count = int(choice)
        days_data = db.get_week_summary(chat_id, days=days_count)
        png_bytes = render_feed_chart_png(days_data, tz_name=tz_label())
        fname = f"feed_chart_{days_count}d_{now_local().strftime('%Y%m%d')}.png"
        bot.delete_message_safe(chat_id, message_id)
        if LAST_FLOATER_MSG_ID.get(chat_id) == message_id:
            LAST_FLOATER_MSG_ID.pop(chat_id, None)
        bot.send_photo(
            chat_id,
            fname,
            png_bytes,
            caption=f"📊 Daily Feed Intake — Last {days_count} Days ({tz_label()})",
        )
        _post_fresh_floater(bot, chat_id)
        return

    if data.startswith("del:"):
        event_id = int(data.split(":", 1)[1])
        removed = db.delete_event_by_id(chat_id, event_id)
        if removed:
            dt_str = format_local(datetime.fromisoformat(removed.event_time_est))
            amt_str = (
                f" ({format_amount(removed.amount_ml)})"
                if removed.amount_ml is not None
                else ""
            )
            bot.send_message(
                chat_id,
                f"🗑️ Deleted: {EVENT_LABELS[removed.event_type]}{amt_str} at {dt_str}",
            )
        _post_fresh_floater(bot, chat_id)
        return

    if data.startswith("feed_amt:"):
        choice = data.split(":", 1)[1]
        if choice == "other":
            _cleanup_pending(bot, chat_id, user_id)
            prompt = bot.send_message(
                chat_id,
                f"✏️ {md_escape(user_name)}, enter feed amount in *mL* (e.g. `95`):",
                parse_mode="Markdown",
            )
            PENDING_INPUTS[(chat_id, user_id)] = PendingAction(
                step="awaiting_feed_amount",
                event_type="feed",
                floater_msg_id=message_id,
                temp_msg_ids=[prompt["message_id"]],
            )
            return

        amount_ml = float(choice)
        bot.edit_message_text(
            chat_id,
            message_id,
            f"🍼 *Feed ({format_amount(amount_ml)})* — choose time ({tz_label()}):",
            parse_mode="Markdown",
            reply_markup=time_choice_keyboard("feed", amount_ml),
        )
        return

    if data.startswith("time:"):
        parts = data.split(":")
        mode = parts[1]
        event_type = parts[2]
        amount_ml = float(parts[3]) if len(parts) > 3 and parts[3] else None

        if mode == "now":
            _commit_and_confirm(
                bot,
                db,
                chat_id=chat_id,
                user_id=user_id,
                user_name=user_name,
                event_type=event_type,
                event_time=now_local(),
                amount_ml=amount_ml,
                source_floater_id=message_id,
            )
        elif mode.startswith("ago"):
            mins = int(mode[3:])
            _commit_and_confirm(
                bot,
                db,
                chat_id=chat_id,
                user_id=user_id,
                user_name=user_name,
                event_type=event_type,
                event_time=now_local() - timedelta(minutes=mins),
                amount_ml=amount_ml,
                source_floater_id=message_id,
            )
        elif mode == "back":
            amt_txt = f" ({format_amount(amount_ml)})" if amount_ml is not None else ""
            bot.edit_message_text(
                chat_id,
                message_id,
                f"{EVENT_LABELS[event_type]}{amt_txt} — choose time ({tz_label()}):",
                reply_markup=time_choice_keyboard(event_type, amount_ml),
            )
        elif mode == "manual":
            amt_txt = f" ({format_amount(amount_ml)})" if amount_ml is not None else ""
            bot.edit_message_text(
                chat_id,
                message_id,
                f"⌨️ {EVENT_LABELS[event_type]}{amt_txt} — pick offset or type time ({tz_label()}):",
                reply_markup=manual_time_keyboard(event_type, amount_ml),
            )
        elif mode == "type":
            _cleanup_pending(bot, chat_id, user_id)
            prompt = bot.send_message(
                chat_id,
                (
                    f"⌨️ {md_escape(user_name)}, enter *{tz_label()} time* for {EVENT_LABELS[event_type]}\n"
                    "Examples: `18:30`, `6:30 PM`, or `-45m`"
                ),
                parse_mode="Markdown",
            )
            PENDING_INPUTS[(chat_id, user_id)] = PendingAction(
                step="awaiting_manual_time",
                event_type=event_type,
                amount_ml=amount_ml,
                floater_msg_id=message_id,
                temp_msg_ids=[prompt["message_id"]],
            )


def handle_my_chat_member(bot: TelegramClient, cmu: dict[str, Any]) -> None:
    old_status = (cmu.get("old_chat_member") or {}).get("status")
    new_status = (cmu.get("new_chat_member") or {}).get("status")
    chat_id = (cmu.get("chat") or {}).get("id")
    if (
        chat_id is not None
        and is_chat_allowed(chat_id)
        and old_status in ("left", "kicked")
        and new_status in ("member", "administrator")
    ):
        _post_fresh_floater(
            bot,
            chat_id,
            "👶 *Baby Tracker* added! Tap an option below to log or check:",
        )
