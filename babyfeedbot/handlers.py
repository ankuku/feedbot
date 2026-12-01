"""Telegram update handlers (messages, inline callbacks, and group membership)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Optional

from babyfeedbot.charts import (
    CHART_METRICS,
    render_metric_chart_png,
    render_unicode_chart,
)
from babyfeedbot.config import EVENT_LABELS, is_chat_allowed
from babyfeedbot.db import BabyTrackerDB
from babyfeedbot.formatters import (
    format_duration,
    format_event_label,
    format_record_detail,
    format_today_text,
    format_week_text,
    md_escape,
)
from babyfeedbot.keyboards import (
    breast_milk_mode_keyboard,
    chart_metric_keyboard,
    chart_range_keyboard,
    delete_list_keyboard,
    feed_amount_keyboard,
    feed_duration_keyboard,
    feed_source_keyboard,
    main_floater_keyboard,
    med_choice_keyboard,
    med_dose_keyboard,
    more_keyboard,
    optional_step_keyboard,
    other_time_keyboard,
    time_choice_keyboard,
)
from babyfeedbot.tg_client import TelegramClient
from babyfeedbot.time_utils import format_local, now_local, parse_manual_time, tz_label


@dataclass
class DraftEvent:
    """Tracks an in-progress event flow and all temporary messages to clean up."""

    event_type: str
    feed_source: Optional[str] = None
    amount_ml: Optional[float] = None
    duration_min: Optional[float] = None
    event_time: Optional[datetime] = None
    weight_g: Optional[float] = None
    med_name: Optional[str] = None
    med_dose: Optional[str] = None
    comment: Optional[str] = None
    awaiting_step: Optional[str] = None
    floater_msg_id: Optional[int] = None
    temp_msg_ids: list[int] = field(default_factory=list)


DRAFTS: dict[tuple[int, int], DraftEvent] = {}
LAST_FLOATER_MSG_ID: dict[int, int] = {}


def _user_display_name(user: Optional[dict[str, Any]]) -> str:
    if not user:
        return "Caregiver"
    return user.get("first_name") or user.get("username") or "Caregiver"


def _post_fresh_floater(
    bot: TelegramClient,
    chat_id: int,
    text: str = "👶 *Baby Tracker*: tap an option:",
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


def _cleanup_temps(bot: TelegramClient, chat_id: int, draft: Optional[DraftEvent]) -> None:
    if not draft:
        return
    for mid in draft.temp_msg_ids:
        bot.delete_message_safe(chat_id, mid)
    draft.temp_msg_ids.clear()


def _discard_draft(bot: TelegramClient, chat_id: int, user_id: int) -> None:
    draft = DRAFTS.pop((chat_id, user_id), None)
    _cleanup_temps(bot, chat_id, draft)


def _draft_header(draft: DraftEvent) -> str:
    return format_event_label(
        draft.event_type,
        feed_source=draft.feed_source,
        amount_ml=draft.amount_ml,
        duration_min=draft.duration_min,
        weight_g=draft.weight_g,
        med_name=draft.med_name,
        med_dose=draft.med_dose,
    )


def _time_back_cb(draft: DraftEvent) -> str:
    if draft.event_type == "feed":
        if draft.duration_min is not None:
            return "bm_mode:duration"
        if draft.feed_source == "breast_milk":
            return "bm_mode:amount"
        return "feed_src:formula"
    if draft.event_type == "meds":
        return "act:meds"
    return "nav:menu"


def _show_optional_step(
    bot: TelegramClient,
    chat_id: int,
    draft: DraftEvent,
    *,
    edit_msg_id: Optional[int] = None,
) -> None:
    assert draft.event_time is not None
    time_str = format_local(draft.event_time)
    text = f"{_draft_header(draft)} at *{time_str}*\nAdd optional details or tap Skip:"
    kb = optional_step_keyboard(include_weight=(draft.event_type == "diaper"))
    if edit_msg_id is not None:
        bot.edit_message_text(chat_id, edit_msg_id, text, parse_mode="Markdown", reply_markup=kb)
        draft.floater_msg_id = edit_msg_id
    else:
        draft.floater_msg_id = _post_fresh_floater(bot, chat_id, text, kb)


def _commit_draft(
    bot: TelegramClient,
    db: BabyTrackerDB,
    *,
    chat_id: int,
    user_id: int,
    user_name: str,
    draft: DraftEvent,
) -> None:
    """Persist draft event, delete temp/floater messages, post 1-line log + fresh floater."""
    _cleanup_temps(bot, chat_id, draft)
    DRAFTS.pop((chat_id, user_id), None)

    if draft.floater_msg_id is not None:
        bot.delete_message_safe(chat_id, draft.floater_msg_id)
        if LAST_FLOATER_MSG_ID.get(chat_id) == draft.floater_msg_id:
            LAST_FLOATER_MSG_ID.pop(chat_id, None)

    event_time = draft.event_time or now_local()
    duration_note = ""
    if draft.event_type == "wake":
        last_sleep = db.get_last_sleep_before(chat_id, event_time)
        if last_sleep and event_time > last_sleep:
            dur = format_duration((event_time - last_sleep).total_seconds())
            duration_note = f" (slept {dur})"

    db.log_event(
        chat_id=chat_id,
        user_id=user_id,
        user_name=user_name,
        event_type=draft.event_type,
        event_time=event_time,
        amount_ml=draft.amount_ml,
        feed_source=draft.feed_source,
        duration_min=draft.duration_min,
        weight_g=draft.weight_g,
        med_name=draft.med_name,
        med_dose=draft.med_dose,
        comment=draft.comment,
    )

    label_str = _draft_header(draft)
    time_str = format_local(event_time)
    comment_str = f" 💬 _{md_escape(draft.comment)}_" if draft.comment else ""

    bot.send_message(
        chat_id,
        f"{label_str}: *{time_str}*{duration_note} (_{md_escape(user_name)}_){comment_str}",
        parse_mode="Markdown",
    )
    _post_fresh_floater(bot, chat_id)


def _handle_undo(bot: TelegramClient, db: BabyTrackerDB, chat_id: int) -> None:
    removed = db.undo_last_event(chat_id)
    if not removed:
        _post_fresh_floater(bot, chat_id, "Nothing to undo yet.")
        return
    dt_str = format_local(datetime.fromisoformat(removed.event_time_est))
    bot.send_message(
        chat_id,
        f"↩️ Removed: {format_record_detail(removed)} at {dt_str}",
        parse_mode="Markdown",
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
            "👋 Welcome! *Baby Tracker* is ready: tap an option below:",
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
        _discard_draft(bot, chat_id, user_id)

        if cmd in ("/start", "/menu"):
            _post_fresh_floater(bot, chat_id)
        elif cmd == "/feed":
            fid = _post_fresh_floater(
                bot, chat_id, "🍼 *Feed*: choose type:", feed_source_keyboard()
            )
            DRAFTS[(chat_id, user_id)] = DraftEvent(event_type="feed", floater_msg_id=fid)
        elif cmd == "/meds":
            fid = _post_fresh_floater(
                bot, chat_id, "💊 *Meds*: choose medicine or supplement:", med_choice_keyboard()
            )
            DRAFTS[(chat_id, user_id)] = DraftEvent(event_type="meds", floater_msg_id=fid)
        elif cmd in ("/diaper", "/sleep", "/wake", "/poop"):
            etype = cmd[1:]
            fid = _post_fresh_floater(
                bot,
                chat_id,
                f"{EVENT_LABELS[etype]}: choose time ({tz_label()}):",
                time_choice_keyboard(),
            )
            DRAFTS[(chat_id, user_id)] = DraftEvent(event_type=etype, floater_msg_id=fid)
        elif cmd == "/today":
            _post_fresh_floater(bot, chat_id, format_today_text(db, chat_id))
        elif cmd == "/week":
            _post_fresh_floater(bot, chat_id, format_week_text(db, chat_id), more_keyboard())
        elif cmd == "/chart":
            _post_fresh_floater(
                bot, chat_id, "📊 *Charts*: choose a metric:", chart_metric_keyboard()
            )
        elif cmd == "/undo":
            _handle_undo(bot, db, chat_id)
        return

    draft = DRAFTS.get((chat_id, user_id))
    if not draft or not draft.awaiting_step:
        return

    if msg_id is not None:
        draft.temp_msg_ids.append(msg_id)

    step = draft.awaiting_step

    if step == "awaiting_feed_amount":
        cleaned = text.lower().replace("ml", "").strip()
        try:
            amount_ml = float(cleaned)
            if amount_ml <= 0 or amount_ml > 2000:
                raise ValueError
        except ValueError:
            warn = bot.send_message(
                chat_id, "⚠️ Enter a valid number in mL (e.g. `95`):", parse_mode="Markdown"
            )
            draft.temp_msg_ids.append(warn["message_id"])
            return

        draft.amount_ml = amount_ml
        draft.duration_min = None
        draft.awaiting_step = None
        _cleanup_temps(bot, chat_id, draft)
        prompt_text = f"{_draft_header(draft)}: choose time ({tz_label()}):"
        kb = time_choice_keyboard(_time_back_cb(draft))
        if draft.floater_msg_id is not None:
            bot.edit_message_text(
                chat_id, draft.floater_msg_id, prompt_text, parse_mode="Markdown", reply_markup=kb
            )
        else:
            draft.floater_msg_id = _post_fresh_floater(bot, chat_id, prompt_text, kb)
        return

    if step == "awaiting_feed_duration":
        cleaned = text.lower().replace("min", "").replace("m", "").strip()
        try:
            mins = float(cleaned)
            if mins <= 0 or mins > 240:
                raise ValueError
        except ValueError:
            warn = bot.send_message(
                chat_id, "⚠️ Enter a valid duration in minutes (e.g. `18`):", parse_mode="Markdown"
            )
            draft.temp_msg_ids.append(warn["message_id"])
            return

        draft.duration_min = mins
        draft.amount_ml = None
        draft.awaiting_step = None
        _cleanup_temps(bot, chat_id, draft)
        prompt_text = f"{_draft_header(draft)}: choose time ({tz_label()}):"
        kb = time_choice_keyboard(_time_back_cb(draft))
        if draft.floater_msg_id is not None:
            bot.edit_message_text(
                chat_id, draft.floater_msg_id, prompt_text, parse_mode="Markdown", reply_markup=kb
            )
        else:
            draft.floater_msg_id = _post_fresh_floater(bot, chat_id, prompt_text, kb)
        return

    if step == "awaiting_med_name":
        med_name = text[:80].strip()
        if not med_name:
            warn = bot.send_message(chat_id, "⚠️ Please enter a medicine/supplement name:")
            draft.temp_msg_ids.append(warn["message_id"])
            return

        draft.med_name = med_name
        draft.med_dose = None
        draft.awaiting_step = None
        _cleanup_temps(bot, chat_id, draft)
        prompt_text = f"💊 *{md_escape(med_name)}*: choose dose:"
        kb = med_dose_keyboard(med_name)
        if draft.floater_msg_id is not None:
            bot.edit_message_text(
                chat_id, draft.floater_msg_id, prompt_text, parse_mode="Markdown", reply_markup=kb
            )
        else:
            draft.floater_msg_id = _post_fresh_floater(bot, chat_id, prompt_text, kb)
        return

    if step == "awaiting_med_dose":
        med_dose = text[:40].strip()
        if not med_dose:
            warn = bot.send_message(chat_id, "⚠️ Please enter a dose (e.g. `1.25 mL`):", parse_mode="Markdown")
            draft.temp_msg_ids.append(warn["message_id"])
            return

        draft.med_dose = med_dose
        draft.awaiting_step = None
        _cleanup_temps(bot, chat_id, draft)
        prompt_text = f"{_draft_header(draft)}: choose time ({tz_label()}):"
        kb = time_choice_keyboard(_time_back_cb(draft))
        if draft.floater_msg_id is not None:
            bot.edit_message_text(
                chat_id, draft.floater_msg_id, prompt_text, parse_mode="Markdown", reply_markup=kb
            )
        else:
            draft.floater_msg_id = _post_fresh_floater(bot, chat_id, prompt_text, kb)
        return

    if step == "awaiting_other_time":
        try:
            event_time = parse_manual_time(text)
        except ValueError as exc:
            warn = bot.send_message(chat_id, f"⚠️ {exc}")
            draft.temp_msg_ids.append(warn["message_id"])
            return

        draft.event_time = event_time
        draft.awaiting_step = None
        _cleanup_temps(bot, chat_id, draft)
        _show_optional_step(bot, chat_id, draft, edit_msg_id=draft.floater_msg_id)
        return

    if step == "awaiting_weight":
        cleaned = text.lower().replace("g", "").strip()
        try:
            grams = float(cleaned)
            if grams < 0 or grams > 2000:
                raise ValueError
        except ValueError:
            warn = bot.send_message(
                chat_id, "⚠️ Enter a valid diaper weight in grams (e.g. `45`):", parse_mode="Markdown"
            )
            draft.temp_msg_ids.append(warn["message_id"])
            return

        draft.weight_g = grams
        draft.awaiting_step = None
        _cleanup_temps(bot, chat_id, draft)
        _show_optional_step(bot, chat_id, draft, edit_msg_id=draft.floater_msg_id)
        return

    if step == "awaiting_comment":
        draft.comment = text[:200]
        draft.awaiting_step = None
        _commit_draft(
            bot,
            db,
            chat_id=chat_id,
            user_id=user_id,
            user_name=user_name,
            draft=draft,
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
        _discard_draft(bot, chat_id, user_id)
        bot.edit_message_text(
            chat_id,
            message_id,
            "👶 *Baby Tracker*: tap an option:",
            parse_mode="Markdown",
            reply_markup=main_floater_keyboard(),
        )
        return

    if data.startswith("act:"):
        action = data.split(":", 1)[1]
        _discard_draft(bot, chat_id, user_id)
        if action == "feed":
            DRAFTS[(chat_id, user_id)] = DraftEvent(event_type="feed", floater_msg_id=message_id)
            bot.edit_message_text(
                chat_id,
                message_id,
                "🍼 *Feed*: choose type:",
                parse_mode="Markdown",
                reply_markup=feed_source_keyboard(),
            )
        elif action == "today":
            bot.edit_message_text(
                chat_id,
                message_id,
                format_today_text(db, chat_id),
                parse_mode="Markdown",
                reply_markup=main_floater_keyboard(),
            )
        elif action == "more":
            bot.edit_message_text(
                chat_id,
                message_id,
                "⚙️ *More Options*:",
                parse_mode="Markdown",
                reply_markup=more_keyboard(),
            )
        elif action == "meds":
            DRAFTS[(chat_id, user_id)] = DraftEvent(event_type="meds", floater_msg_id=message_id)
            bot.edit_message_text(
                chat_id,
                message_id,
                "💊 *Meds*: choose medicine or supplement:",
                parse_mode="Markdown",
                reply_markup=med_choice_keyboard(),
            )
        elif action in ("diaper", "sleep", "wake", "poop"):
            DRAFTS[(chat_id, user_id)] = DraftEvent(event_type=action, floater_msg_id=message_id)
            bot.edit_message_text(
                chat_id,
                message_id,
                f"{EVENT_LABELS[action]}: choose time ({tz_label()}):",
                reply_markup=time_choice_keyboard("nav:menu"),
            )
        return

    if data.startswith("med_pick:"):
        choice = data.split(":", 1)[1]
        draft = DRAFTS.get((chat_id, user_id)) or DraftEvent(event_type="meds")
        draft.event_type = "meds"
        draft.floater_msg_id = message_id
        DRAFTS[(chat_id, user_id)] = draft

        if choice == "other":
            _cleanup_temps(bot, chat_id, draft)
            prompt = bot.send_message(
                chat_id,
                f"✏️ {md_escape(user_name)}, enter the medicine/supplement name:",
                parse_mode="Markdown",
            )
            draft.awaiting_step = "awaiting_med_name"
            draft.temp_msg_ids.append(prompt["message_id"])
            return

        draft.med_name = choice
        draft.med_dose = None
        bot.edit_message_text(
            chat_id,
            message_id,
            f"💊 *{md_escape(choice)}*: choose dose:",
            parse_mode="Markdown",
            reply_markup=med_dose_keyboard(choice),
        )
        return

    if data.startswith("med_dose:"):
        choice = data.split(":", 1)[1]
        draft = DRAFTS.get((chat_id, user_id)) or DraftEvent(event_type="meds")
        draft.event_type = "meds"
        draft.floater_msg_id = message_id
        DRAFTS[(chat_id, user_id)] = draft

        if choice == "other":
            _cleanup_temps(bot, chat_id, draft)
            prompt = bot.send_message(
                chat_id,
                f"✏️ {md_escape(user_name)}, enter the dose (e.g. `1.25 mL` or `1 drop`):",
                parse_mode="Markdown",
            )
            draft.awaiting_step = "awaiting_med_dose"
            draft.temp_msg_ids.append(prompt["message_id"])
            return

        draft.med_dose = None if choice == "skip" else choice
        bot.edit_message_text(
            chat_id,
            message_id,
            f"{_draft_header(draft)}: choose time ({tz_label()}):",
            parse_mode="Markdown",
            reply_markup=time_choice_keyboard(_time_back_cb(draft)),
        )
        return

    if data.startswith("feed_src:"):
        source = data.split(":", 1)[1]
        draft = DRAFTS.get((chat_id, user_id)) or DraftEvent(event_type="feed")
        draft.event_type = "feed"
        draft.feed_source = source
        draft.amount_ml = None
        draft.duration_min = None
        draft.floater_msg_id = message_id
        DRAFTS[(chat_id, user_id)] = draft

        if source == "formula":
            bot.edit_message_text(
                chat_id,
                message_id,
                "🍼 *Formula*: choose amount (mL):",
                parse_mode="Markdown",
                reply_markup=feed_amount_keyboard(),
            )
        else:
            bot.edit_message_text(
                chat_id,
                message_id,
                "🤱 *Breast milk*: log by amount or duration?",
                parse_mode="Markdown",
                reply_markup=breast_milk_mode_keyboard(),
            )
        return

    if data.startswith("bm_mode:"):
        mode = data.split(":", 1)[1]
        draft = DRAFTS.get((chat_id, user_id)) or DraftEvent(
            event_type="feed", feed_source="breast_milk"
        )
        draft.feed_source = "breast_milk"
        draft.floater_msg_id = message_id
        DRAFTS[(chat_id, user_id)] = draft

        if mode == "amount":
            bot.edit_message_text(
                chat_id,
                message_id,
                "🤱 *Breast milk*: choose amount (mL):",
                parse_mode="Markdown",
                reply_markup=feed_amount_keyboard(),
            )
        else:
            bot.edit_message_text(
                chat_id,
                message_id,
                "🤱 *Breast milk*: choose nursing duration (min):",
                parse_mode="Markdown",
                reply_markup=feed_duration_keyboard(),
            )
        return

    if data.startswith("feed_amt:"):
        choice = data.split(":", 1)[1]
        draft = DRAFTS.get((chat_id, user_id)) or DraftEvent(event_type="feed")
        draft.floater_msg_id = message_id
        DRAFTS[(chat_id, user_id)] = draft

        if choice == "other":
            _cleanup_temps(bot, chat_id, draft)
            prompt = bot.send_message(
                chat_id,
                f"✏️ {md_escape(user_name)}, enter feed amount in *mL* (e.g. `95`):",
                parse_mode="Markdown",
            )
            draft.awaiting_step = "awaiting_feed_amount"
            draft.temp_msg_ids.append(prompt["message_id"])
            return

        draft.amount_ml = float(choice)
        draft.duration_min = None
        bot.edit_message_text(
            chat_id,
            message_id,
            f"{_draft_header(draft)}: choose time ({tz_label()}):",
            parse_mode="Markdown",
            reply_markup=time_choice_keyboard(_time_back_cb(draft)),
        )
        return

    if data.startswith("feed_dur:"):
        choice = data.split(":", 1)[1]
        draft = DRAFTS.get((chat_id, user_id)) or DraftEvent(
            event_type="feed", feed_source="breast_milk"
        )
        draft.floater_msg_id = message_id
        DRAFTS[(chat_id, user_id)] = draft

        if choice == "other":
            _cleanup_temps(bot, chat_id, draft)
            prompt = bot.send_message(
                chat_id,
                f"✏️ {md_escape(user_name)}, enter nursing duration in *min* (e.g. `18`):",
                parse_mode="Markdown",
            )
            draft.awaiting_step = "awaiting_feed_duration"
            draft.temp_msg_ids.append(prompt["message_id"])
            return

        draft.duration_min = float(choice)
        draft.amount_ml = None
        bot.edit_message_text(
            chat_id,
            message_id,
            f"{_draft_header(draft)}: choose time ({tz_label()}):",
            parse_mode="Markdown",
            reply_markup=time_choice_keyboard(_time_back_cb(draft)),
        )
        return

    if data.startswith("time:"):
        mode = data.split(":", 1)[1]
        draft = DRAFTS.get((chat_id, user_id))
        if not draft:
            bot.edit_message_text(
                chat_id,
                message_id,
                "👶 *Baby Tracker*: tap an option:",
                parse_mode="Markdown",
                reply_markup=main_floater_keyboard(),
            )
            return

        draft.floater_msg_id = message_id

        if mode == "now":
            draft.event_time = now_local()
            _show_optional_step(bot, chat_id, draft, edit_msg_id=message_id)
        elif mode.startswith("ago"):
            mins = int(mode[3:])
            draft.event_time = now_local() - timedelta(minutes=mins)
            _show_optional_step(bot, chat_id, draft, edit_msg_id=message_id)
        elif mode == "other":
            bot.edit_message_text(
                chat_id,
                message_id,
                f"⌨️ {_draft_header(draft)}: pick offset or type time ({tz_label()}):",
                parse_mode="Markdown",
                reply_markup=other_time_keyboard(),
            )
        elif mode == "back":
            bot.edit_message_text(
                chat_id,
                message_id,
                f"{_draft_header(draft)}: choose time ({tz_label()}):",
                parse_mode="Markdown",
                reply_markup=time_choice_keyboard(_time_back_cb(draft)),
            )
        elif mode == "type":
            _cleanup_temps(bot, chat_id, draft)
            prompt = bot.send_message(
                chat_id,
                (
                    f"⌨️ {md_escape(user_name)}, enter *{tz_label()} time* for {_draft_header(draft)}\n"
                    "Examples: `18:30`, `6:30 PM`, or `-45m`"
                ),
                parse_mode="Markdown",
            )
            draft.awaiting_step = "awaiting_other_time"
            draft.temp_msg_ids.append(prompt["message_id"])
        return

    if data.startswith("opt:"):
        action = data.split(":", 1)[1]
        draft = DRAFTS.get((chat_id, user_id))
        if not draft:
            bot.edit_message_text(
                chat_id,
                message_id,
                "👶 *Baby Tracker*: tap an option:",
                parse_mode="Markdown",
                reply_markup=main_floater_keyboard(),
            )
            return

        draft.floater_msg_id = message_id

        if action == "skip":
            _commit_draft(
                bot,
                db,
                chat_id=chat_id,
                user_id=user_id,
                user_name=user_name,
                draft=draft,
            )
        elif action == "back":
            bot.edit_message_text(
                chat_id,
                message_id,
                f"{_draft_header(draft)}: choose time ({tz_label()}):",
                parse_mode="Markdown",
                reply_markup=time_choice_keyboard(_time_back_cb(draft)),
            )
        elif action == "weight":
            _cleanup_temps(bot, chat_id, draft)
            prompt = bot.send_message(
                chat_id,
                f"⚖️ {md_escape(user_name)}, enter diaper weight in *grams* (e.g. `45`):",
                parse_mode="Markdown",
            )
            draft.awaiting_step = "awaiting_weight"
            draft.temp_msg_ids.append(prompt["message_id"])
        elif action == "comment":
            _cleanup_temps(bot, chat_id, draft)
            prompt = bot.send_message(
                chat_id,
                f"💬 {md_escape(user_name)}, enter a short comment (e.g. `spit up a little`):",
                parse_mode="Markdown",
            )
            draft.awaiting_step = "awaiting_comment"
            draft.temp_msg_ids.append(prompt["message_id"])
        return

    if data.startswith("more:"):
        sub = data.split(":", 1)[1]
        if sub == "charts":
            bot.edit_message_text(
                chat_id,
                message_id,
                "📊 *Charts*: choose a metric:",
                parse_mode="Markdown",
                reply_markup=chart_metric_keyboard(),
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
        elif sub == "undo":
            _handle_undo(bot, db, chat_id)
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

    if data.startswith("chart_m:"):
        metric = data.split(":", 1)[1]
        label = CHART_METRICS[metric]["label"]
        bot.edit_message_text(
            chat_id,
            message_id,
            f"📊 *{label}*: choose range:",
            parse_mode="Markdown",
            reply_markup=chart_range_keyboard(metric),
        )
        return

    if data.startswith("chart_r:"):
        _, metric, rng = data.split(":", 2)
        label = CHART_METRICS[metric]["label"]
        if rng == "u7":
            days_data = db.get_week_summary(chat_id, days=7)
            text_chart = (
                f"📉 *7-Day {label} ({tz_label()})*\n"
                f"{render_unicode_chart(days_data, metric=metric)}"
            )
            bot.edit_message_text(
                chat_id,
                message_id,
                text_chart,
                parse_mode="Markdown",
                reply_markup=chart_range_keyboard(metric),
            )
            return

        days_count = int(rng)
        days_data = db.get_week_summary(chat_id, days=days_count)
        png_bytes = render_metric_chart_png(days_data, metric=metric, tz_name=tz_label())
        fname = f"baby_{metric}_{days_count}d_{now_local().strftime('%Y%m%d')}.png"
        bot.delete_message_safe(chat_id, message_id)
        if LAST_FLOATER_MSG_ID.get(chat_id) == message_id:
            LAST_FLOATER_MSG_ID.pop(chat_id, None)
        bot.send_photo(
            chat_id,
            fname,
            png_bytes,
            caption=f"📊 {label}: Last {days_count} Days ({tz_label()})",
        )
        _post_fresh_floater(bot, chat_id)
        return

    if data.startswith("del:"):
        event_id = int(data.split(":", 1)[1])
        removed = db.delete_event_by_id(chat_id, event_id)
        if removed:
            dt_str = format_local(datetime.fromisoformat(removed.event_time_est))
            bot.send_message(
                chat_id,
                f"🗑️ Deleted: {format_record_detail(removed)} at {dt_str}",
                parse_mode="Markdown",
            )
        _post_fresh_floater(bot, chat_id)
        return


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
