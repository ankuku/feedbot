"""Entrypoint and polling loop for babyfeedmonitorbot (OpenWrt stdlib)."""

from __future__ import annotations

import logging
import time
import urllib.error
from pathlib import Path

from babyfeedbot.config import (
    ALLOWED_CHAT_IDS,
    BACKUP_INTERVAL_SECS,
    DATA_DIR,
    RETRY_INTERVAL_SECS,
    STARTUP_TIMEOUT_SECS,
    load_bot_token,
)
from babyfeedbot.db import BabyTrackerDB
from babyfeedbot.handlers import handle_callback, handle_message, handle_my_chat_member
from babyfeedbot.tg_client import TelegramClient
from babyfeedbot.time_utils import now_local, tz_label

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("babyfeedbot")

_BACKUP_STAMP_FILE = DATA_DIR / ".last_backup"


def _maybe_run_weekly_backup(bot: TelegramClient, db: BabyTrackerDB) -> None:
    """Send a weekly SQLite backup to allowed group chats if 7 days have elapsed."""
    if not ALLOWED_CHAT_IDS or not db.db_path.exists():
        return
    now_ts = time.time()
    last_ts = 0.0
    if _BACKUP_STAMP_FILE.exists():
        try:
            last_ts = float(_BACKUP_STAMP_FILE.read_text(encoding="utf-8").strip())
        except ValueError:
            last_ts = 0.0
    if now_ts - last_ts < BACKUP_INTERVAL_SECS:
        return

    db_bytes = db.db_path.read_bytes()
    fname = f"baby_tracker_weekly_{now_local().strftime('%Y%m%d')}.db"
    for chat_id in ALLOWED_CHAT_IDS:
        try:
            bot.send_document(chat_id, fname, db_bytes, caption="💾 Weekly auto-backup")
        except Exception as exc:
            logger.warning("Weekly backup failed for chat %s: %s", chat_id, exc)
    _BACKUP_STAMP_FILE.write_text(str(int(now_ts)), encoding="utf-8")


def main() -> None:
    bot = TelegramClient(load_bot_token())
    db = BabyTrackerDB()

    logger.info("babyfeedmonitorbot (modular OpenWrt stdlib) started.")

    commands_registered = False
    startup_deadline = time.monotonic() + STARTUP_TIMEOUT_SECS
    offset = 0
    while True:
        try:
            if not commands_registered:
                bot.call(
                    "setMyCommands",
                    {
                        "commands": [
                            {"command": "menu", "description": "Show baby tracker menu"},
                            {"command": "feed", "description": "Log a feed (mL)"},
                            {"command": "diaper", "description": "Log a diaper change"},
                            {"command": "sleep", "description": "Log sleep start"},
                            {"command": "wake", "description": "Log wake up"},
                            {"command": "poop", "description": "Log poop"},
                            {"command": "meds", "description": "Log vitamin D or medicine"},
                            {"command": "today", "description": f"Show today's summary ({tz_label()})"},
                            {"command": "week", "description": f"Show 7-day summary ({tz_label()})"},
                            {"command": "chart", "description": "Show charts (feed, sleep, diaper, poop, meds)"},
                            {"command": "undo", "description": "Undo the last entry"},
                        ]
                    },
                )
                commands_registered = True

            _maybe_run_weekly_backup(bot, db)
            updates = bot.call(
                "getUpdates",
                {
                    "offset": offset,
                    "timeout": 30,
                    "allowed_updates": ["message", "callback_query", "my_chat_member"],
                },
                timeout=40,
            )
            for upd in updates or []:
                offset = max(offset, upd["update_id"] + 1)
                try:
                    if "message" in upd:
                        handle_message(bot, db, upd["message"])
                    elif "callback_query" in upd:
                        handle_callback(bot, db, upd["callback_query"])
                    elif "my_chat_member" in upd:
                        handle_my_chat_member(bot, upd["my_chat_member"])
                except Exception as exc:
                    logger.exception("Failed handling update %s: %s", upd.get("update_id"), exc)
        except urllib.error.URLError as exc:
            if not commands_registered and time.monotonic() >= startup_deadline:
                logger.error("Startup network timeout after %ss: %s", STARTUP_TIMEOUT_SECS, exc)
                raise SystemExit(1) from exc
            logger.warning("Network error: %s, retrying in %ss", exc, RETRY_INTERVAL_SECS)
            time.sleep(RETRY_INTERVAL_SECS)
        except Exception as exc:
            if not commands_registered and time.monotonic() >= startup_deadline:
                logger.error("Startup failed after %ss: %s", STARTUP_TIMEOUT_SECS, exc)
                raise SystemExit(1) from exc
            logger.exception("Unexpected error: %s, retrying in %ss", exc, RETRY_INTERVAL_SECS)
            time.sleep(RETRY_INTERVAL_SECS)


if __name__ == "__main__":
    main()
