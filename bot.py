"""Telegram group bot for tracking baby feeds, diapers, sleep, wake, and poop."""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

import httpx
from dotenv import load_dotenv
from telegram import (
    BotCommand,
    ForceReply,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from telegram.request import HTTPXRequest

from db import BabyTrackerDB
from time_utils import format_est, now_est, parse_manual_time

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

FEED_PRESETS_ML = [20, 40, 60, 80, 100, 120]

EVENT_LABELS = {
    "feed": "🍼 Feed",
    "diaper": "🧷 Diaper",
    "sleep": "😴 Sleep",
    "wake": "☀️ Wake up",
    "poop": "💩 Poop",
}

_RAW_TOKEN_RE = re.compile(r"^\d+:[A-Za-z0-9_-]{20,}$")


@dataclass
class PendingAction:
    """Tracks a user's in-progress manual input in a chat."""

    step: str  # "awaiting_feed_amount" | "awaiting_manual_time"
    event_type: str
    amount_ml: Optional[float] = None


# Keyed by (chat_id, user_id) so caregivers in the same group don't collide.
PENDING_INPUTS: dict[tuple[int, int], PendingAction] = {}

db = BabyTrackerDB()


def load_bot_token() -> str:
    """Load Telegram bot token from environment or raw .env file."""
    env_path = Path(__file__).parent / ".env"
    load_dotenv(env_path)

    for key in ("TELEGRAM_BOT_TOKEN", "BOT_TOKEN", "TOKEN"):
        val = os.getenv(key, "").strip()
        if val:
            return val

    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            candidate = line.strip()
            if _RAW_TOKEN_RE.match(candidate):
                return candidate

    raise RuntimeError(
        "Bot token not found. Set TELEGRAM_BOT_TOKEN in .env or environment."
    )


def main_floater_keyboard() -> InlineKeyboardMarkup:
    """Build the main 2-column floater menu."""
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🍼 Feed", callback_data="act:feed"),
                InlineKeyboardButton("🧷 Diaper", callback_data="act:diaper"),
            ],
            [
                InlineKeyboardButton("😴 Sleep", callback_data="act:sleep"),
                InlineKeyboardButton("☀️ Wake up", callback_data="act:wake"),
            ],
            [
                InlineKeyboardButton("💩 Poop", callback_data="act:poop"),
                InlineKeyboardButton("📊 Today", callback_data="act:today"),
            ],
        ]
    )


def feed_amount_keyboard() -> InlineKeyboardMarkup:
    """Build even 2-column floater for Feed mL presets + Other."""
    rows = []
    for i in range(0, len(FEED_PRESETS_ML), 2):
        left = FEED_PRESETS_ML[i]
        right = FEED_PRESETS_ML[i + 1]
        rows.append(
            [
                InlineKeyboardButton(f"{left} mL", callback_data=f"feed_amt:{left}"),
                InlineKeyboardButton(f"{right} mL", callback_data=f"feed_amt:{right}"),
            ]
        )
    rows.append(
        [
            InlineKeyboardButton("✏️ Other (mL)", callback_data="feed_amt:other"),
            InlineKeyboardButton("❌ Cancel", callback_data="nav:cancel"),
        ]
    )
    return InlineKeyboardMarkup(rows)


def time_choice_keyboard(
    event_type: str, amount_ml: Optional[float] = None
) -> InlineKeyboardMarkup:
    """Build Now / Manual time floater for any event."""
    amt_part = f":{int(amount_ml) if amount_ml and amount_ml.is_integer() else amount_ml}" if amount_ml is not None else ""
    back_cb = "act:feed" if event_type == "feed" else "nav:menu"
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "🕒 Now", callback_data=f"time:now:{event_type}{amt_part}"
                ),
                InlineKeyboardButton(
                    "⌨️ Manual", callback_data=f"time:manual:{event_type}{amt_part}"
                ),
            ],
            [
                InlineKeyboardButton("⬅️ Back", callback_data=back_cb),
                InlineKeyboardButton("❌ Cancel", callback_data="nav:cancel"),
            ],
        ]
    )


def _user_display_name(update: Update) -> str:
    user = update.effective_user
    if not user:
        return "Caregiver"
    return user.first_name or user.username or "Caregiver"


def _format_amount(amount_ml: float) -> str:
    return f"{int(amount_ml)} mL" if float(amount_ml).is_integer() else f"{amount_ml:g} mL"


def _format_duration(delta_seconds: float) -> str:
    total_mins = max(0, int(delta_seconds // 60))
    hours, mins = divmod(total_mins, 60)
    if hours and mins:
        return f"{hours}h {mins}m"
    if hours:
        return f"{hours}h"
    return f"{mins}m"


def _format_today_text(chat_id: int) -> str:
    summary = db.get_today_summary(chat_id)
    total_ml = summary["feed_total_ml"]
    total_ml_str = _format_amount(total_ml)

    lines = [
        f"📊 *Summary for {summary['date_str']} (EST)*",
        f"• 🍼 Feeds: *{summary['feed_count']}* ({total_ml_str})",
        f"• 🧷 Diapers: *{summary['diaper_count']}*",
        f"• 💩 Poops: *{summary['poop_count']}*",
        f"• 😴 Sleeps: *{summary['sleep_count']}* | ☀️ Wakes: *{summary['wake_count']}*",
    ]

    latest = summary["latest"]
    if latest:
        lines.append("\n*Latest:*")
        for etype in ("feed", "diaper", "sleep", "wake", "poop"):
            rec = latest.get(etype)
            if not rec:
                continue
            dt_str = format_est(datetime.fromisoformat(rec.event_time_est))
            extra = f" ({_format_amount(rec.amount_ml)})" if rec.amount_ml is not None else ""
            lines.append(f"• {EVENT_LABELS[etype]}{extra} — {dt_str} by {rec.user_name}")

    return "\n".join(lines)


async def send_floater(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    text: str = "👶 *Baby Tracker* — tap an option:",
) -> None:
    """Send the main floater menu to the active chat."""
    chat = update.effective_chat
    if not chat:
        return
    await context.bot.send_message(
        chat_id=chat.id,
        text=text,
        parse_mode="Markdown",
        reply_markup=main_floater_keyboard(),
    )


async def _commit_and_confirm(
    *,
    chat_id: int,
    user_id: int,
    user_name: str,
    event_type: str,
    event_time: datetime,
    amount_ml: Optional[float],
    context: ContextTypes.DEFAULT_TYPE,
) -> None:
    """Persist event to SQLite, post confirmation, and re-post main floater."""
    duration_note = ""
    if event_type == "wake":
        last_sleep = db.get_last_sleep_before(chat_id, event_time)
        if last_sleep and event_time > last_sleep:
            dur = _format_duration((event_time - last_sleep).total_seconds())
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
    amt_str = f" *{_format_amount(amount_ml)}*" if amount_ml is not None else ""
    time_str = format_est(event_time)

    await context.bot.send_message(
        chat_id=chat_id,
        text=f"✅ {label}{amt_str} logged for *{time_str}*{duration_note} — _{user_name}_",
        parse_mode="Markdown",
    )
    await context.bot.send_message(
        chat_id=chat_id,
        text="👶 *Baby Tracker* — tap an option:",
        parse_mode="Markdown",
        reply_markup=main_floater_keyboard(),
    )


# ---------------------------------------------------------------------------
# Command & Group-Join Handlers
# ---------------------------------------------------------------------------


async def cmd_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await send_floater(update, context)


async def cmd_feed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.effective_chat:
        return
    await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text="🍼 *Feed* — choose amount (mL):",
        parse_mode="Markdown",
        reply_markup=feed_amount_keyboard(),
    )


async def _send_time_prompt_for_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE, event_type: str
) -> None:
    if not update.effective_chat:
        return
    await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=f"{EVENT_LABELS[event_type]} — choose time (EST):",
        reply_markup=time_choice_keyboard(event_type),
    )


async def cmd_diaper(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _send_time_prompt_for_command(update, context, "diaper")


async def cmd_sleep(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _send_time_prompt_for_command(update, context, "sleep")


async def cmd_wake(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _send_time_prompt_for_command(update, context, "wake")


async def cmd_poop(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _send_time_prompt_for_command(update, context, "poop")


async def cmd_today(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.effective_chat:
        return
    await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=_format_today_text(update.effective_chat.id),
        parse_mode="Markdown",
        reply_markup=main_floater_keyboard(),
    )


async def cmd_undo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.effective_chat:
        return
    removed = db.undo_last_event(update.effective_chat.id)
    if not removed:
        await context.bot.send_message(
            chat_id=update.effective_chat.id,
            text="Nothing to undo yet.",
            reply_markup=main_floater_keyboard(),
        )
        return
    dt_str = format_est(datetime.fromisoformat(removed.event_time_est))
    amt_str = f" ({_format_amount(removed.amount_ml)})" if removed.amount_ml is not None else ""
    await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=f"↩️ Removed: {EVENT_LABELS[removed.event_type]}{amt_str} at {dt_str}",
        reply_markup=main_floater_keyboard(),
    )


async def on_new_members(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show the floater menu whenever anyone joins the group."""
    await send_floater(
        update,
        context,
        "👋 Welcome! *Baby Tracker* is ready — tap an option below:",
    )


async def on_my_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show the floater menu when the bot itself is added to a group."""
    cmu = update.my_chat_member
    if not cmu:
        return
    old_status = cmu.old_chat_member.status
    new_status = cmu.new_chat_member.status
    if old_status in ("left", "kicked") and new_status in ("member", "administrator"):
        await context.bot.send_message(
            chat_id=cmu.chat.id,
            text="👶 *Baby Tracker* added! Tap an option below to log or check:",
            parse_mode="Markdown",
            reply_markup=main_floater_keyboard(),
        )


# ---------------------------------------------------------------------------
# Inline Floater Callback Handler
# ---------------------------------------------------------------------------


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data or not update.effective_chat or not update.effective_user:
        return

    await query.answer()
    chat_id = update.effective_chat.id
    user_id = update.effective_user.id
    user_name = _user_display_name(update)
    data = query.data

    if data == "nav:menu":
        PENDING_INPUTS.pop((chat_id, user_id), None)
        await query.edit_message_text(
            text="👶 *Baby Tracker* — tap an option:",
            parse_mode="Markdown",
            reply_markup=main_floater_keyboard(),
        )
        return

    if data == "nav:cancel":
        PENDING_INPUTS.pop((chat_id, user_id), None)
        await query.edit_message_text(
            text="👶 *Baby Tracker* — tap an option:",
            parse_mode="Markdown",
            reply_markup=main_floater_keyboard(),
        )
        return

    if data.startswith("act:"):
        action = data.split(":", 1)[1]
        if action == "feed":
            await query.edit_message_text(
                text="🍼 *Feed* — choose amount (mL):",
                parse_mode="Markdown",
                reply_markup=feed_amount_keyboard(),
            )
        elif action == "today":
            await query.edit_message_text(
                text=_format_today_text(chat_id),
                parse_mode="Markdown",
                reply_markup=main_floater_keyboard(),
            )
        elif action in ("diaper", "sleep", "wake", "poop"):
            await query.edit_message_text(
                text=f"{EVENT_LABELS[action]} — choose time (EST):",
                reply_markup=time_choice_keyboard(action),
            )
        return

    if data.startswith("feed_amt:"):
        choice = data.split(":", 1)[1]
        if choice == "other":
            PENDING_INPUTS[(chat_id, user_id)] = PendingAction(
                step="awaiting_feed_amount",
                event_type="feed",
            )
            await context.bot.send_message(
                chat_id=chat_id,
                text=f"✏️ {user_name}, reply with the feed amount in *mL* (e.g. `95`):",
                parse_mode="Markdown",
                reply_markup=ForceReply(selective=True),
            )
            return

        amount_ml = float(choice)
        await query.edit_message_text(
            text=f"🍼 *Feed ({_format_amount(amount_ml)})* — choose time (EST):",
            parse_mode="Markdown",
            reply_markup=time_choice_keyboard("feed", amount_ml),
        )
        return

    if data.startswith("time:"):
        parts = data.split(":")
        mode = parts[1]  # now | manual
        event_type = parts[2]
        amount_ml = float(parts[3]) if len(parts) > 3 and parts[3] else None

        if mode == "now":
            PENDING_INPUTS.pop((chat_id, user_id), None)
            await query.edit_message_text(
                text=f"Logging {EVENT_LABELS[event_type]}...",
            )
            await _commit_and_confirm(
                chat_id=chat_id,
                user_id=user_id,
                user_name=user_name,
                event_type=event_type,
                event_time=now_est(),
                amount_ml=amount_ml,
                context=context,
            )
            return

        if mode == "manual":
            PENDING_INPUTS[(chat_id, user_id)] = PendingAction(
                step="awaiting_manual_time",
                event_type=event_type,
                amount_ml=amount_ml,
            )
            await context.bot.send_message(
                chat_id=chat_id,
                text=(
                    f"⌨️ {user_name}, reply with the *EST time* for {EVENT_LABELS[event_type]}\n"
                    "Examples: `18:30`, `6:30 PM`, or `-15m`"
                ),
                parse_mode="Markdown",
                reply_markup=ForceReply(selective=True),
            )
            return


# ---------------------------------------------------------------------------
# Text Input Handler (for Feed 'Other' mL and 'Manual' time)
# ---------------------------------------------------------------------------


async def on_text_reply(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if (
        not update.message
        or not update.message.text
        or not update.effective_chat
        or not update.effective_user
    ):
        return

    chat_id = update.effective_chat.id
    user_id = update.effective_user.id
    user_name = _user_display_name(update)
    pending = PENDING_INPUTS.get((chat_id, user_id))
    if not pending:
        return

    text = update.message.text.strip()

    if pending.step == "awaiting_feed_amount":
        cleaned = text.lower().replace("ml", "").strip()
        try:
            amount_ml = float(cleaned)
            if amount_ml <= 0 or amount_ml > 2000:
                raise ValueError
        except ValueError:
            await update.message.reply_text(
                "⚠️ Please enter a valid positive number in mL (e.g. `95`).",
                parse_mode="Markdown",
                reply_markup=ForceReply(selective=True),
            )
            return

        PENDING_INPUTS.pop((chat_id, user_id), None)
        await context.bot.send_message(
            chat_id=chat_id,
            text=f"🍼 *Feed ({_format_amount(amount_ml)})* — choose time (EST):",
            parse_mode="Markdown",
            reply_markup=time_choice_keyboard("feed", amount_ml),
        )
        return

    if pending.step == "awaiting_manual_time":
        try:
            event_time = parse_manual_time(text)
        except ValueError as exc:
            await update.message.reply_text(
                f"⚠️ {exc}",
                reply_markup=ForceReply(selective=True),
            )
            return

        PENDING_INPUTS.pop((chat_id, user_id), None)
        await _commit_and_confirm(
            chat_id=chat_id,
            user_id=user_id,
            user_name=user_name,
            event_type=pending.event_type,
            event_time=event_time,
            amount_ml=pending.amount_ml,
            context=context,
        )


async def post_init(application: Application) -> None:
    """Register bot commands in Telegram's '/' menu."""
    await application.bot.set_my_commands(
        [
            BotCommand("menu", "Show baby tracker menu"),
            BotCommand("feed", "Log a feed (mL)"),
            BotCommand("diaper", "Log a diaper change"),
            BotCommand("sleep", "Log sleep start"),
            BotCommand("wake", "Log wake up"),
            BotCommand("poop", "Log poop"),
            BotCommand("today", "Show today's summary (EST)"),
            BotCommand("undo", "Undo the last entry"),
        ]
    )


def build_ipv4_request() -> HTTPXRequest:
    """Create an HTTPXRequest pinned to IPv4 (avoids IPv6 connect timeouts)."""
    return HTTPXRequest(
        httpx_kwargs={"transport": httpx.AsyncHTTPTransport(local_address="0.0.0.0")}
    )


def main() -> None:
    token = load_bot_token()
    app = (
        Application.builder()
        .token(token)
        .request(build_ipv4_request())
        .get_updates_request(build_ipv4_request())
        .post_init(post_init)
        .build()
    )

    app.add_handler(CommandHandler(["start", "menu"], cmd_menu))
    app.add_handler(CommandHandler("feed", cmd_feed))
    app.add_handler(CommandHandler("diaper", cmd_diaper))
    app.add_handler(CommandHandler("sleep", cmd_sleep))
    app.add_handler(CommandHandler("wake", cmd_wake))
    app.add_handler(CommandHandler("poop", cmd_poop))
    app.add_handler(CommandHandler("today", cmd_today))
    app.add_handler(CommandHandler("undo", cmd_undo))

    app.add_handler(
        MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, on_new_members)
    )
    app.add_handler(ChatMemberHandler(on_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text_reply))

    logger.info("Starting babyfeedmonitorbot (EST / metric)...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
